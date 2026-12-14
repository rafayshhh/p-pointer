"""Native computer-use wire formats and strict translation; no model-name guessing."""
import json
import math
import base64
from .actions import DesktopAction


def plain(value):
    return value.model_dump(exclude_none=True) if hasattr(value, "model_dump") else dict(value)


def translate(provider, name, params, size, target, cursor=None):
    from .providers import ProviderError
    p = dict(params)
    action = dict(intent=p.get("intent") or f"Native {name} request",
                  expected_result="Inspect the updated screenshot and verify the requested operation",
                  target_window=target)
    def point(pair):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ProviderError("missing_native_coordinates")
        result = []
        for v, extent in zip(pair, size):
            if type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v < extent:
                raise ProviderError("invalid_native_coordinates")
            result.append(min(999, round(v / extent * 1000)))
        return result
    if provider == "gemini":
        from .executor import ACTION_ALIASES, extract_coordinates, extract_destination_coordinates, has_coordinates
        canonical = ACTION_ALIASES.get(name)
        decision = p.get("safety_decision", {})
        if decision.get("decision") == "block":
            raise ProviderError("blocked_by_safety")
        action["safety_note"] = decision.get("explanation", "")
        if has_coordinates(p):
            action["x"], action["y"] = [round(n) for n in extract_coordinates(p)]
        if canonical == "drag_and_drop":
            dest = extract_destination_coordinates(p)
            if dest is None: raise ProviderError("missing_native_coordinates")
            action["end_x"], action["end_y"] = map(round, dest)
        if canonical == "type": action["text"] = p.get("text", p.get("content"))
        if canonical in {"press_key", "key_down", "key_up"}: action["keys"] = [p.get("key")]
        if canonical == "hotkey":
            keys = p.get("keys", [])
            action["keys"] = keys.split("+") if isinstance(keys, str) else keys
        if canonical == "scroll":
            action.update(direction=p.get("direction"), amount=max(1, math.ceil(p.get("magnitude_in_pixels", 100) / 100)))
        if canonical == "wait": action["seconds"] = float(p.get("seconds", p.get("duration", 1)))
        action["action"] = canonical
    else:
        aliases = {"left_click": "click", "mouse_move": "move", "screenshot": "take_screenshot",
                   "left_click_drag": "drag_and_drop", "key": "hotkey", "keypress": "hotkey",
                   "drag": "draw_path", "left_mouse_down": "mouse_down", "left_mouse_up": "mouse_up",
                   "zoom": "capture_region", "hold_key": "hold_key"}
        action["action"] = aliases.get(name, name)
        coordinate = p.get("coordinate", [p["x"], p["y"]] if "x" in p and "y" in p else None)
        if coordinate is None and name in {"left_click", "right_click", "middle_click", "double_click", "triple_click", "left_mouse_down", "left_mouse_up", "scroll"}:
            coordinate = cursor
        if coordinate is not None:
            action["x"], action["y"] = point(coordinate)
        if name == "click":
            button = p.get("button", "left")
            if button not in {"left", "right", "wheel"}: raise ProviderError("unsupported_mouse_button")
            action["action"] = {"left": "click", "right": "right_click", "wheel": "middle_click"}[button]
        if name == "left_click_drag":
            action["end_x"], action["end_y"] = action.pop("x"), action.pop("y")
            action["x"], action["y"] = point(p.get("start_coordinate"))
        if name == "drag": action["points"] = [point([q["x"], q["y"]]) for q in p.get("path", [])]
        if name == "zoom":
            region = p.get("region", [])
            if len(region) != 4: raise ProviderError("invalid_region")
            action["region"] = point(region[:2]) + point(region[2:])
        if name == "type": action["text"] = p.get("text")
        if name in {"key", "keypress", "hold_key"}:
            action["keys"] = p["keys"] if name == "keypress" else p.get("text", "").split("+")
            action["repeat"] = p.get("repeat", 1)
        if name in {"wait", "hold_key"}: action["seconds"] = float(p.get("duration", 1))
        if name == "scroll":
            if provider == "claude":
                action.update(direction=p.get("scroll_direction"), amount=p.get("scroll_amount"))
            else:
                sx, sy = p.get("scroll_x", 0), p.get("scroll_y", 0)
                if sx and sy: raise ProviderError("diagonal_scroll_not_supported")
                action.update(direction=("right" if sx > 0 else "left") if sx else ("down" if sy > 0 else "up"),
                              amount=max(1, math.ceil(abs(sx or sy) / 100)))
        if name not in {"type", "key", "keypress", "hold_key"}:
            mods = p.get("keys") or (p.get("text", "").split("+") if p.get("text") else [])
            if mods: action["modifiers"] = mods
    try:
        return DesktopAction.model_validate(action)
    except (ValueError, TypeError):
        raise ProviderError("invalid_native_action") from None


def native_turn(session, instruction, results, b64):
    from .providers import Reply, ProviderError, SYSTEM
    s = session
    prompt = SYSTEM.replace("Use desktop_action once per turn.", "Use exactly ONE native computer action per turn. Do not batch actions.")
    if not s.target_window:
        raise ProviderError("missing_observation_context")
    calls = []
    if s.name == "openai":
        content = []
        for r in results:
            checks = s.pending_checks.get(r["id"], [])
            if checks and not r["result"].get("safety_acknowledgement"):
                raise ProviderError("safety_acknowledgement_required")
            item = {"type": "computer_call_output", "call_id": r["id"], "output": {
                "type": "computer_screenshot", "image_url": "data:image/png;base64," + b64}}
            if checks: item["acknowledged_safety_checks"] = checks
            content.append(item)
        content.append({"role": "user", "content": [{"type": "input_text", "text": instruction or json.dumps(results)},
            {"type": "input_image", "image_url": "data:image/png;base64," + b64}]})
        kwargs = dict(model=s.model, instructions=prompt, tools=[{"type": "computer"}], input=content)
        if s.previous_id: kwargs["previous_response_id"] = s.previous_id
        raw = s._request(s.client.responses.create, **kwargs)
        text = raw.output_text or ""
        for c in raw.output:
            if c.type != "computer_call": continue
            actions = getattr(c, "actions", None) or ([c.action] if getattr(c, "action", None) else [])
            if len(actions) != 1: raise ProviderError("native_batch_rejected")
            action = plain(actions[0])
            s.pending_checks[c.call_id] = [plain(q) for q in getattr(c, "pending_safety_checks", [])]
            calls.append((c.call_id, action.pop("type"), action))
    elif s.name == "claude":
        content = [{"type": "tool_result", "tool_use_id": r["id"], "is_error": r["result"].get("status") != "executed",
                    "content": [{"type": "text", "text": json.dumps(r["result"])},
                    {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64}}]} for r in results]
        if instruction:
            content += [{"type": "text", "text": instruction}, {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64}}]
        if s.detail_image:
            content += [{"type": "text", "text": "Zoom result; all action coordinates still refer to the full-display screenshot."},
                        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(s.detail_image).decode("ascii")}}]
            s.detail_image = None
        s.history.append({"role": "user", "content": content})
        raw = s._request(s.client.messages.create, model=s.model, max_tokens=2048, system=prompt,
                        tools=[{"type": "computer_toolset_20260801"}],
                        tool_choice={"type": "auto", "disable_parallel_tool_use": True}, messages=s.history)
        s.history.append({"role": "assistant", "content": [plain(b) for b in raw.content]})
        for entry in s.history[:-2]:
            clean = []
            for block in entry["content"]:
                if block.get("type") == "image": continue
                if block.get("type") == "tool_result" and isinstance(block.get("content"), list):
                    block["content"] = [b for b in block["content"] if b.get("type") != "image"]
                clean.append(block)
            entry["content"] = clean
        text = "\n".join(c.text for c in raw.content if c.type == "text")
        for c in raw.content:
            if c.type == "tool_use":
                if getattr(c, "toolset_name", None) != "computer": raise ProviderError("unsupported_toolset")
                calls.append((c.id, c.name, c.input))
    else:
        content = [{"type": "function_result", "call_id": r["id"], "name": s.native_names[r["id"]],
                    "result": [{"type": "text", "text": json.dumps(r["result"])},
                               {"type": "image", "data": b64, "mime_type": "image/png"}]} for r in results]
        if instruction: content += [{"type": "text", "text": instruction}, {"type": "image", "data": b64, "mime_type": "image/png"}]
        kwargs = dict(model=s.model, system_instruction=prompt, input=content,
                      tools=[{"type": "computer_use", "environment": "desktop", "enable_prompt_injection_detection": True}])
        if s.previous_id: kwargs["previous_interaction_id"] = s.previous_id
        raw = s._request(s.client.interactions.create, **kwargs)
        text = raw.output_text or ""
        calls = [(c.id, c.name, dict(c.arguments)) for c in raw.steps if c.type == "function_call"]
        s.native_names.update({cid: name for cid, name, _ in calls})
    s.previous_id = raw.id
    translated = []
    for cid, name, params in calls:
        action = translate(s.name, name, params, s.image_size, s.target_window, s.cursor)
        if s.pending_checks.get(cid):
            action.safety_note = json.dumps(s.pending_checks[cid])[:2000]
        translated.append((cid, action))
    return Reply(text=text, calls=translated)
