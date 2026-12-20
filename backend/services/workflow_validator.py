from typing import Dict, Any, List, Tuple
from sqlalchemy.orm import Session
from backend.models.conditions import ConditionDefinition

class WorkflowValidationError(Exception):
    def __init__(self, errors: List[str], warnings: List[str] = None):
        super().__init__("; ".join(errors))
        self.errors = errors
        self.warnings = warnings or []


def state_name(state: Any) -> str:
    """A state may be a name or an object with id, name, or label."""
    if isinstance(state, dict):
        raw = state.get("id") or state.get("name") or state.get("label") or ""
        return str(raw).strip()
    if state is None:
        return ""
    return str(state).strip()


def normalize_workflow_definition(definition: Dict[str, Any]) -> Dict[str, Any]:
    """Store states and transition ends as names so validation can compare them."""
    if not isinstance(definition, dict):
        return definition
    normalized = dict(definition)
    states = normalized.get("states")
    if isinstance(states, list):
        normalized["states"] = [state_name(item) for item in states]
    terminals = normalized.get("terminal_states")
    if isinstance(terminals, list):
        normalized["terminal_states"] = [state_name(item) for item in terminals]
    transitions = normalized.get("transitions")
    if isinstance(transitions, list):
        cleaned = []
        for item in transitions:
            if not isinstance(item, dict):
                cleaned.append(item)
                continue
            row = dict(item)
            if isinstance(row.get("from"), (dict, str)) or row.get("from") is not None:
                row["from"] = state_name(row.get("from"))
            if isinstance(row.get("to"), (dict, str)) or row.get("to") is not None:
                row["to"] = state_name(row.get("to")) if row.get("to") not in (None, "") else row.get("to")
            cleaned.append(row)
        normalized["transitions"] = cleaned
    autos = normalized.get("auto_transitions")
    if isinstance(autos, list):
        cleaned_autos = []
        for item in autos:
            if not isinstance(item, dict):
                cleaned_autos.append(item)
                continue
            row = dict(item)
            if row.get("from") is not None:
                row["from"] = state_name(row.get("from"))
            cleaned_autos.append(row)
        normalized["auto_transitions"] = cleaned_autos
    return normalized


def validate_workflow_definition(
    db: Session,
    entity_type: str,
    definition: Dict[str, Any]
) -> Tuple[List[str], List[str]]:
    """
    Validates a WorkflowDefinition draft before publishing (Section 6).

    Recognizes the generic routing/action extensions:
      - ``transitions[].choices``   -> conditional routing targets ({to, when})
      - ``transitions[].when``      -> condition ids that gate a single choice
      - ``transitions[].on_after``  -> declarative post-transition actions
      - ``auto_transitions[].when`` -> data-driven automatic routing
      - ``terminal_states``         -> explicit terminal state designations
      - per-choice ``on_after``     -> side effects scoped to the taken branch

    Returns (errors, warnings).
    """
    errors: List[str] = []
    warnings: List[str] = []

    if not isinstance(definition, dict):
        return ["Definition must be a JSON object"], []

    definition = normalize_workflow_definition(definition)
    states = [name for name in definition.get("states", []) if name]
    transitions = definition.get("transitions", [])
    auto_transitions = definition.get("auto_transitions", []) or []
    terminal_states = definition.get("terminal_states", []) or []

    if not states or not isinstance(states, list):
        errors.append("Workflow definition must contain at least one state in 'states'")
        return errors, warnings

    state_set = set(states)
    if len(state_set) != len(states):
        errors.append("Duplicate state names found in 'states'")

    for ts in terminal_states:
        if ts not in state_set:
            errors.append(f"terminal_states entry '{ts}' does not exist in 'states'")

    seen_transitions = set()
    states_with_outgoing = set()

    def _check_when(when: Any, context: str) -> None:
        if when is None:
            return
        if not isinstance(when, list):
            errors.append(f"{context}: 'when' must be a list of condition IDs")
            return
        for condition_id in when:
            if not condition_id or not str(condition_id).strip():
                continue
            cid = str(condition_id).strip()
            if cid not in valid_condition_ids:
                errors.append(f"{context}: Condition ID '{cid}' does not exist for entity type '{entity_type}'")

    def _check_actions(on_after: Any, context: str) -> None:
        from backend.services.actions import ACTION_TYPE_SET
        if on_after is None:
            return
        if not isinstance(on_after, list):
            errors.append(f"{context}: 'on_after' must be a list of action objects")
            return
        for i, action in enumerate(on_after):
            if not isinstance(action, dict) or not action.get("type"):
                errors.append(f"{context}: on_after[{i}] must be an object with a 'type'")
                continue
            if action["type"] not in ACTION_TYPE_SET:
                errors.append(f"{context}: Unknown action type '{action['type']}'. Fixed registry: {sorted(ACTION_TYPE_SET)}")
            if "params" not in action or not isinstance(action.get("params"), dict):
                errors.append(f"{context}: on_after[{i}] missing 'params' object (empty dict ok)")

    if not isinstance(transitions, list):
        errors.append("Workflow definition must contain at least one transition in 'transitions'")
        return errors, warnings

    invalid_transition_amount = len(transitions) == 0
    if invalid_transition_amount:
        warnings.append("Workflow has no human transitions (create-only / tracking entity types are valid)")

    # Pre-fetch existing conditions for this entity_type or global/all scopes
    et_normalized = (entity_type or "").lower().strip()
    condition_defs = db.query(ConditionDefinition).all()
    valid_condition_ids = {
        c.id for c in condition_defs
        if (c.entity_type or "").lower().strip() in (et_normalized, "global", "all", "*", "")
    }

    for idx, t in enumerate(transitions):
        ctx = f"Transition #{idx + 1}"
        from_state = t.get("from")
        event_type = t.get("event")
        condition_ids = t.get("conditions", []) or t.get("gates", []) or []
        to_state = t.get("to")
        choices = t.get("choices") or []
        on_after = t.get("on_after")

        if not from_state or from_state not in state_set:
            errors.append(f"{ctx}: 'from' state '{from_state}' does not exist in 'states'")
        else:
            states_with_outgoing.add(from_state)

        if not event_type:
            errors.append(f"{ctx}: missing 'event'")

        if choices and to_state:
            errors.append(f"{ctx}: cannot define both 'to' and 'choices' on one transition (ambiguous)")
        if not choices and not to_state:
            errors.append(f"{ctx}: must define either 'to' or a non-empty 'choices' list")

        # Choice / conditional routing resolution
        if choices:
            if not isinstance(choices, list):
                errors.append(f"{ctx}: 'choices' must be a list")
            else:
                if not choices:
                    errors.append(f"{ctx}: 'choices' list is empty (set 'to' or provide at least one choice)")
                for cidx, choice in enumerate(choices):
                    cctx = f"{ctx} choice #{cidx + 1}"
                    if not isinstance(choice, dict):
                        errors.append(f"{cctx}: must be an object with 'to' and 'when'")
                        continue
                    c_to = choice.get("to")
                    if not c_to or c_to not in state_set:
                        errors.append(f"{cctx}: 'to' state '{c_to}' does not exist in 'states'")
                    else:
                        states_with_outgoing.add(from_state)
                    _check_when(choice.get("when"), cctx)
                    _check_actions(choice.get("on_after"), cctx)
                _check_actions(on_after, ctx)
        else:
            if to_state and to_state not in state_set:
                errors.append(f"{ctx}: 'to' state '{to_state}' does not exist in 'states'")
            elif to_state and from_state in state_set:
                states_with_outgoing.add(from_state)
            _check_when(t.get("when"), ctx)
            _check_actions(on_after, ctx)

        pair = (from_state, event_type)
        if pair in seen_transitions:
            errors.append(f"Duplicate transition detected: from '{from_state}' on event '{event_type}'")
        seen_transitions.add(pair)

        if not isinstance(condition_ids, list):
            errors.append(f"{ctx}: 'conditions' must be a list of condition IDs")
        else:
            for condition_id in condition_ids:
                if not condition_id or not str(condition_id).strip():
                    continue
                cid = str(condition_id).strip()
                if cid not in valid_condition_ids:
                    errors.append(f"{ctx}: Condition ID '{cid}' does not exist for entity type '{entity_type}'")

    # Auto transitions: data-driven routing after every state change
    if not isinstance(auto_transitions, list):
        errors.append("'auto_transitions' must be a list")
    else:
        for aidx, a in enumerate(auto_transitions):
            actx = f"auto_transitions[{aidx}]"
            if not isinstance(a, dict):
                errors.append(f"{actx}: must be an object with 'from', 'event', and 'when'")
                continue
            a_from = a.get("from")
            a_event = a.get("event")
            if a_from not in state_set:
                errors.append(f"{actx}: 'from' state '{a_from}' does not exist in 'states'")
            if not a_event:
                errors.append(f"{actx}: missing 'event'")
            _check_when(a.get("when"), actx)
            # The auto transition must resolve to an actual transition row
            if a_event and (a_from, a_event) not in seen_transitions:
                errors.append(f"{actx}: event '{a_event}' from state '{a_from}' has no matching 'transitions' entry (auto transitions fire real workflow events)")

    # Validate node metadata (Enterprise rules for Router, Start, Stop, and Task nodes)
    nodes = definition.get("nodes", []) or []
    start_state_name = states[0] if states else None
    
    if isinstance(nodes, list):
        for n in nodes:
            if isinstance(n, dict):
                n_name = n.get("name") or "unnamed"
                n_kind = n.get("kind") or "state"
                
                if n_kind == "start":
                    start_state_name = n_name
                
                cond_id = n.get("condition_id")
                if cond_id and str(cond_id).strip() and str(cond_id).strip() not in valid_condition_ids:
                    errors.append(f"Node '{n_name}': Condition ID '{str(cond_id).strip()}' does not exist for entity type '{entity_type}'")
                for c_id in (n.get("conditions") or []):
                    if c_id and str(c_id).strip() and str(c_id).strip() not in valid_condition_ids:
                        errors.append(f"Node '{n_name}': Condition ID '{str(c_id).strip()}' does not exist for entity type '{entity_type}'")
                
                # Enterprise Condition / Router Node rules: Condition assigned + both TRUE and FALSE outlets connected
                if n_kind in ("condition", "router"):
                    active_conds = (n.get("conditions") or [])
                    has_cond = bool(cond_id and str(cond_id).strip()) or bool(active_conds and len(active_conds) > 0)
                    if not has_cond:
                        errors.append(f"Condition node '{n_name}' must have a condition assigned" if n_kind == "condition" else f"Router '{n_name}' must have a condition assigned")
                    
                    # Check outgoing branches
                    outgoing_events = {t.get("event") for t in transitions if t.get("from") == n_name}
                    for at in auto_transitions:
                        if isinstance(at, dict) and at.get("from") == n_name and at.get("event"):
                            outgoing_events.add(at.get("event"))
                    
                    if "TRUE" not in outgoing_events:
                        errors.append(f"Condition node '{n_name}' is missing an outgoing TRUE branch" if n_kind == "condition" else f"Router '{n_name}' is missing an outgoing TRUE branch")
                    if "FALSE" not in outgoing_events:
                        errors.append(f"Condition node '{n_name}' is missing an outgoing FALSE branch" if n_kind == "condition" else f"Router '{n_name}' is missing an outgoing FALSE branch")

                # Stop node warning if outgoing lines exist
                if n_kind in ("stop", "end"):
                    if n_name in states_with_outgoing:
                        warnings.append(f"Stop node '{n_name}' has outgoing transitions")

                outgoing_rows = [t for t in transitions if isinstance(t, dict) and t.get("from") == n_name]
                if n_kind == "task":
                    from backend.services.human_workflow import node_role_ids
                    if not node_role_ids(n):
                        errors.append(f"Task node '{n_name}' must have at least one assignment role")
                    if len(outgoing_rows) == 0:
                        errors.append(f"Task node '{n_name}' must have one positive outgoing line")
                    if len(outgoing_rows) > 2:
                        errors.append(f"Task node '{n_name}' can have at most two outgoing lines: one positive and one negative")
                    kinds = []
                    for idx, row in enumerate(outgoing_rows):
                        explicit = str(row.get("line_kind") or "").strip().lower()
                        kinds.append(explicit if explicit in ("positive", "negative") else ("negative" if idx == 1 else "positive"))
                    if kinds and "positive" not in kinds:
                        errors.append(f"Task node '{n_name}' must have one positive outgoing line")
                    if kinds.count("negative") > 1:
                        errors.append(f"Task node '{n_name}' can have only one negative outgoing line")
                    if kinds.count("positive") > 1:
                        errors.append(f"Task node '{n_name}' can have only one positive outgoing line")

                if n_kind == "manual":
                    if len(outgoing_rows) < 2:
                        errors.append(f"Manual Input node '{n_name}' must have more than one outgoing option")
                    for row in outgoing_rows:
                        if str(row.get("line_kind") or "").strip().lower() == "negative":
                            errors.append(f"Manual Input node '{n_name}' cannot have a negative outgoing line")
                    incoming_from_wait = False
                    for t in transitions:
                        if isinstance(t, dict) and t.get("to") == n_name:
                            src = next((item for item in nodes if isinstance(item, dict) and item.get("name") == t.get("from")), None)
                            if src and src.get("kind") == "wait":
                                incoming_from_wait = True
                    if incoming_from_wait:
                        warnings.append(f"Wait node cannot precede Manual Input node '{n_name}'")

    # Reachability analysis from initial/start state
    if start_state_name and start_state_name in state_set:
        reachable = {start_state_name}
        queue = [start_state_name]
        while queue:
            curr = queue.pop(0)
            for t in transitions:
                if t.get("from") == curr:
                    to_st = t.get("to")
                    if to_st and to_st in state_set and to_st not in reachable:
                        reachable.add(to_st)
                        queue.append(to_st)
                    for ch in (t.get("choices") or []):
                        if isinstance(ch, dict):
                            ch_to = ch.get("to")
                            if ch_to and ch_to in state_set and ch_to not in reachable:
                                reachable.add(ch_to)
                                queue.append(ch_to)
        unreachable = state_set - reachable
        for un in sorted(unreachable):
            warnings.append(f"State '{un}' is unreachable from start state '{start_state_name}'")

    # Terminal-state warnings use explicit config; no hardcoded names.
    for s in states:
        if s not in states_with_outgoing and s not in terminal_states:
            warnings.append(f"State '{s}' has no outgoing transitions (add to 'terminal_states' if intentional)")

    return errors, warnings