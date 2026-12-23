"""Resolve relative window placement and the observations required to confirm it.

Geometry is computed against the recorded viewport. Admission, mutation and waiting
for a matching screen report remain in the presentation tool.
"""
from __future__ import annotations

from ..registry import ToolFailed


def _window_expectations(message, presentation_area=None, before_report=None, arrangement=None):
    """Use the existing closed completion vocabulary; no model or extra judge."""
    from ...completion import tab_window

    expected = []
    targets, op = message["targets"], message["op"]
    def add(predicate, ids, values, phase="drawn", tolerance=None):
        expected.append({"id": f"{message['commandId']}:{len(expected)}", "predicate": predicate,
                         "targets": ids, "expected": values, "essential": True,
                         "requiredPhase": phase, "tolerance": tolerance})
    if op == "close":
        add("closed", targets, {"value": True})
        return expected
    if op == "hide" or op == "opacity" and message["instances"][0]["view"]["opacity"] == 0:
        value = {"hidden": True} if op == "hide" else {"opacity": 0.0}
        add("view_state", targets, value, phase="committed")
        add("visible", targets, {"value": False}, phase="committed")
        add("open", targets, {"value": True}, phase="committed")
        return expected
    if op in ("group", "ungroup"):
        # Membership is observed on each original registered window even when
        # responsive layout tucks one of them. It does not claim a new media draw.
        # Exact source/payload and causal property-owner fences still apply.
        for state in message["instances"]:
            add("source_exact", [state["id"]], {"sourceRef": state["sourceRef"]}, phase="committed")
            add("view_state", [state["id"]], {"group": state["view"]["group"]}, phase="committed")
        add("open", targets, {"value": True}, phase="committed")
        return expected
    for state in message["instances"]:
        add("source_exact", [state["id"]], {"sourceRef": state["sourceRef"]})
    add("media_ready", targets, {"decoded": True, "drawn": True})
    add("visible", targets, {"value": not (op == "opacity" and message["instances"][0]["view"]["opacity"] == 0)})
    if op in ("opacity", "restore"):
        key = {"opacity": "opacity", "restore": "hidden"}[op]
        for state in message["instances"]:
            add("view_state", [state["id"]], {key: state["view"][key]})
    if op in ("open", "duplicate", "split"):
        for state in message["instances"]:
            controls = ["close", "move", "resize"]
            if state["sourceRef"]["kind"] in ("live", "saved-image", "composite"):
                controls += ["zoom", "pan"]
            add("control", [state["id"]], {"each": controls, "independent": True})
    if op == "split":
        add("independent_windows", targets, {"count": len(targets), "distinctRoots": True})
        add("content_size", targets, {"minWidth": 240, "minHeight": 180})
    fit_size = False
    if op == "zoom":
        add("zoom", targets, {"value": message["instances"][0]["view"]["zoom"]})
        for state in message["instances"]:
            fence = message["fence"]["targets"][state["id"]]
            changed = {key for key, value in fence["committedPropertyVersions"].items()
                       if value != fence["basePropertyVersions"].get(key)}
            if "pan" in changed:
                add("pan", [state["id"]], {"center": state["view"]["pan"]})
            fit_size = fit_size or "geometry" in changed
    if op == "pan":
        add("pan", targets, {"center": message["instances"][0]["view"]["pan"]})
    if op == "front":
        scope = (before_report or {}).get("foreground")
        own_roots = {row.get("rootId") for row in (before_report or {}).get("items", []) if row["id"] in targets}
        if (scope and scope.get("scope") == "workspace-windows"
                and own_roots & {root.get("rootId") for root in scope.get("roots") or ()}):
            add("front", targets, {"scope": scope["scope"], "hostId": scope["hostId"],
                "above": [row["rootId"] for row in scope["roots"] if row["rootId"] not in own_roots]})
        elif scope and scope.get("scope") == "workspace-windows":
            # The window lives inside one of the host's roots, not as a root of its own: in the Project workspace
            # every native window is mounted in the study artifacts beside the document windows (main.ts
            # onPresentation), so the stage's foreground never lists it and could never prove it in front (will-leaf,
            # 30 Oct: front on the open reference photo timed out, and the user was told to ask again). Its Tab's own
            # order proves it: in front is above every window shown on that Tab (workspace_observation.front, the
            # window highest on the Tab), by the z the studio measured for each.
            add("front", targets, {"scope": "tab-windows", "above": [
                row["id"] for row in before_report.get("items", [])
                if row["id"] not in targets and tab_window(row) and row.get("open") is True
                and row.get("visible") is True and row.get("connected") is True
                and type(row.get("z")) in (int, float)]})
        else:
            above = [row['id'] for row in (before_report or {}).get('items', [])
                     if row['id'] not in targets and row.get('open') and row.get('visible') and row.get('connected')]
            add("front", targets, {"above": above})
    if (op in ("move", "resize") or fit_size) and len(message["instances"]) == 1:
        state = message["instances"][0]
        geometry = state["geometryIntent"]
        size = geometry["size"]
        if op == "move" and size is None and before_report is not None:
            import math
            original = next((row for row in before_report["items"] if row["id"] == state["id"]), None)
            target = message["fence"]["targets"][state["id"]]
            rect = original.get("rect") if original is not None else None
            if (original is not None and original.get("open") is True
                    and original.get("visible") is True and original.get("connected") is True
                    and original.get("lifetimeGeneration") == state["lifetimeGeneration"]
                    and original.get("sourceGeneration") == state["sourceGeneration"]
                    and original.get("sourceRef") == state["sourceRef"]
                    and original.get("sourceToken") == target["sourceToken"]
                    and original.get("propertyVersions", {}).get("rect") == target["basePropertyVersions"].get("geometry")
                    and isinstance(rect, (list, tuple)) and len(rect) == 4
                    and all(type(v) in (int, float) and math.isfinite(v) for v in rect)
                    and rect[2] > 0 and rect[3] > 0):
                size = rect[2:]  # original accepted dimensions, never the later draw ACK
        if size is not None and presentation_area is not None:
            # The renderer fits viewport-CSS intent to this issuing report's
            # measured host/viewport intersection. Never infer it from the ACK.
            left, top, width, height = presentation_area
            w, h = max(1, min(size[0], width)), max(1, min(size[1], height))
            x, y = geometry["position"]
            if fit_size and before_report:
                original = next((row for row in before_report["items"] if row["id"] == state["id"]), None)
                if original and original.get("rect"):
                    x, y = original["rect"][:2]
            rect = [max(left, min(x, left + width - w)),
                    max(top, min(y, top + height - h)), w, h]
            add("rect", targets, {"rect": rect}, tolerance=2)
    if op in ("arrange", "open") and arrangement is not None:
        add("rect", targets, {"rect": arrangement}, tolerance=2)
    # Unknown-size geometry still cannot establish the requested rectangle.
    return expected


def _limited_resize(relative, original, target, *, width_only=False):
    """Explain a viewport limit so a successful fit is never reported as an exact multiplier."""
    if not relative or "fit" in relative:
        return ""
    for i, axis in enumerate(("width", "height"), start=2):
        if round(original[i] * relative.get(axis, 1)) > target[i]:
            size = f"{target[2]} px wide" if width_only else f"{target[2]} × {target[3]} px"
            return f"Fitted to the available space at {size}."
    return ""


def _relative_rect(rect, area, *, relative=None, align=None):
    """Resolve a single relative request against the accepted, measured rectangle."""
    import math
    if not _rectangle(rect) or not _rectangle(area):
        raise ToolFailed("the window or available area is not measurable", next="bring the window into view")
    x, y, w, h = rect
    left, top, width, height = area
    if align is not None:
        if relative is not None or align not in ("left", "right", "top", "bottom", "center"):
            raise ToolFailed("choose one alignment", next="use left, right, top, bottom or center", argument=True)
        if align in ("left", "right", "center"):
            x = left + (width - w) * {"left": 0, "right": 1, "center": .5}[align]
        if align in ("top", "bottom", "center"):
            y = top + (height - h) * {"top": 0, "bottom": 1, "center": .5}[align]
    elif relative == {"fit": True} and relative["fit"] is True:
        factor = min(width / w, height / h)
        w, h = w * factor, h * factor
    elif (isinstance(relative, dict) and relative and set(relative) <= {"width", "height"}
          and all(type(v) in (int, float) and math.isfinite(v) and 0 < v <= 16 for v in relative.values())):
        w *= relative.get("width", 1)
        h *= relative.get("height", 1)
    else:
        raise ToolFailed("use positive width or height factors, or fit", next="use width 2 for twice as wide", argument=True)
    w, h = min(w, width), min(h, height)
    return [round(max(left, min(x, left + width - w))), round(max(top, min(y, top + height - h))),
            max(1, round(w)), max(1, round(h))]


def _rectangle(value) -> bool:
    import math
    return (isinstance(value, (list, tuple)) and len(value) == 4
            and all(type(v) in (int, float) and math.isfinite(v) for v in value)
            and value[2] > 0 and value[3] > 0)


def _not_shown_where(row, report) -> str:
    """Where a window open but laid out nowhere is, from the report: on another Tab than the one in front (its
    arrangement's Tab and the Tab strip's titles), or plainly not shown there."""
    from ...untrusted import inline
    from ...workspace_observation import front

    tab = (((row or {}).get("view") or {}).get("arrangement") or {}).get("tab")
    now = front(report)
    strip = next((i for i in report.get("items") or () if i.get("id") == "workspace-tabs"), None)
    tabs = ((((strip or {}).get("view") or {}).get("legacy") or {}).get("workspace") or {}).get("tabs") or ()
    titles = {t.get("id"): t.get("title") for t in tabs if isinstance(t, dict)}
    if tab and now.get("tab") and tab != now["tab"]:
        there = f'the "{inline(titles[tab], 80)}" Tab' if titles.get(tab) else "another Tab"
        here = f'the "{inline(now["tabTitle"], 80)}" Tab' if now.get("tabTitle") else "another Tab"
        return f"it is on {there}, and {here} is in front"
    return "it is not shown on the Tab in front"


def _placement_issue(state, row, report):
    """Why the report's `row` cannot place anything against the Core's window `state` now, or None when it can.
    One truth for what is on screen: the Core says what the window is, the report where it is.

    - "disagrees": the report and the Core differ about the window (no row, another lifetime or source, an older
      version or another owner of one of its properties): the report may simply be behind, so Hooke asks the studio
      for a fresh one and looks again before it says so (`_native_present`).
    - "gone": the Core has it closed.
    - "hidden": the same window, open in both, laid out nowhere the person sees (on a Tab not in front, hidden):
      nothing can be placed against it, and nobody changed it.

    Each comes with the check that failed, in words. A studio in the background paints nothing, so no window in it
    reports visible: one laid out shown there (`screen.laid_out`) still anchors, as `completion` counts it shown."""
    from ...screen import laid_out

    if not state.open:
        return "gone", "it was closed"
    if row is None:
        return "disagrees", "the studio's report does not show it"
    if (row.get("lifetimeGeneration") != state.lifetime_generation
            or row.get("sourceGeneration") != state.source_generation):
        return "disagrees", "the studio's report shows another opening of it"
    if row.get("sourceRef") != state.source.to_wire():
        return "disagrees", "the studio's report shows another source in it"
    for k, v in state.property_versions.items():
        name = "rect" if k == "geometry" else k
        if row.get("propertyVersions", {}).get(name) != v:
            return "disagrees", f"the studio's report has another version of its {name} than the app"
        if row.get("propertyOwners", {}).get(name) != state.owners.get(k):
            return "disagrees", f"the studio's report has another owner of its {name} than the app"
    if row.get("open") is not True:
        return "disagrees", "the studio's report shows it closed"
    shown = row.get("visible") is True or (report.get("visible") is False and laid_out(row))
    if row.get("connected") is not True or not shown or not _rectangle(row.get("rect")):
        return "hidden", _not_shown_where(row, report)
    return None


def _placement_observation(states, report, ids):
    """Exact original CSS geometry, shared by initial and later placement. A window that cannot anchor raises with
    `placement` set to why (`_placement_issue`) and its reason in words."""
    import copy
    from ...presentations import PresentationError
    area = report["viewport"].get("presentationArea")
    if not _rectangle(area):
        raise PresentationError("layout_unavailable", "beside needs the original measured visible presentation area",
                                next="show the workspace and ask again")
    rows = {row["id"]: row for row in report["items"]}
    observed = {}
    for iid in ids:
        state, row = states[iid], rows.get(iid)
        issue = _placement_issue(state, row, report)
        if issue is not None:
            kind, why = issue
            error = PresentationError("target_hidden" if kind == "hidden" else "target_revised",
                                      f"window {iid} cannot be placed against: {why}",
                                      next="show that window, then arrange again" if kind == "hidden" else None)
            error.placement, error.why = kind, why
            raise error
        # Placement depends on the original window, source and owned geometry,
        # not the next camera sample or paint receipt. A live anchor redraws while
        # the new source is being prepared without moving or changing owners.
        observed[iid] = {key: copy.deepcopy(row.get(key)) for key in (
            "id", "rootId", "workspaceId", "rect", "open", "visible", "connected",
            "sourceRef", "sourceToken", "sourceGeneration", "lifetimeGeneration",
            "propertyVersions", "propertyOwners")}
    return copy.deepcopy(area), observed


def _opening_basis(relation, states, report, size):
    """Fit only the new child beside its original parent, before first paint."""
    import math
    from ...presentations import PresentationError
    if (set(relation) - {'kind','reference','gapPx','align','side'} or relation.get('kind') != 'beside'
            or relation.get('align','top') != 'top'):
        raise PresentationError('invalid_action', 'initial placement supports an exact top-aligned beside relation')
    area, observed = _placement_observation(states, report, (relation['reference'],))
    anchor = observed[relation['reference']]
    gap = relation.get('gapPx',12)
    if type(gap) not in (int,float) or not math.isfinite(gap) or gap < 0:
        raise PresentationError('invalid_action','initial placement needs a nonnegative finite gap')
    if not isinstance(size,(list,tuple)) or len(size) != 2 or any(type(n) not in (int,float) or n <= 0 or not math.isfinite(n) for n in size):
        raise PresentationError('source_unavailable','initial placement needs original image dimensions')
    left, top, width, height = anchor['rect']
    sides = [relation['side']] if 'side' in relation else ['right','left']
    for side in sides:
        if side not in ('right','left'):
            raise PresentationError('invalid_action','initial placement side must be left or right')
        room = area[0]+area[2]-left-width-gap if side == 'right' else left-area[0]-gap
        available_height = area[1]+area[3]-top
        child_width = min(360,room,max(0,available_height-44)*size[0]/size[1])
        child_height = max(180+44,child_width*size[1]/size[0]+44)
        if child_width < 240 or child_height > available_height or top < area[1]:
            continue
        x = left+width+gap if side == 'right' else left-gap-child_width
        rect = [x,top,child_width,child_height]
        normalized = {'kind':'beside','reference':relation['reference'],'gapPx':gap,'align':'top','side':side}
        return rect, area, anchor, normalized
    raise PresentationError('constraint_conflict','There is not enough space beside this report for its captured view.',
                            next='move or resize the report, or open the capture from Research')


def _arrangement_basis(action, states, report):
    """Resolve beside from original observed CSS geometry, without fitting or resizing."""
    import copy
    import math
    from ...presentations import PresentationError

    relation, targets = action.values["relation"], action.values["targets"]
    if set(relation) - {"kind", "reference", "gapPx", "align", "side"}:
        raise PresentationError("invalid_action", "arrangement has undeclared arguments")
    if (len(targets) != 1 or relation.get("kind") != "beside"
            or relation.get("align", "top") != "top"
            or relation.get("reference") is None or relation["reference"] in targets):
        raise PresentationError("capability_unsupported", "installed beside needs one target and a distinct reference with top alignment",
                                next="choose one window and a distinct reference with top alignment")
    gap = relation.get("gapPx", 12)
    sides = [relation["side"]] if "side" in relation else ["right", "left"]
    if (type(gap) not in (int, float) or not math.isfinite(gap) or gap < 0
            or any(side not in ("left", "right") for side in sides)):
        raise PresentationError("invalid_action", "beside needs a nonnegative finite gap and left or right side")
    area, observed = _placement_observation(states, report, (targets[0], relation["reference"]))
    target, anchor = observed[targets[0]]["rect"], observed[relation["reference"]]["rect"]
    for side in sides:
        x = anchor[0] + anchor[2] + gap if side == "right" else anchor[0] - gap - target[2]
        rect = [x, anchor[1], target[2], target[3]]
        if (not all(math.isfinite(v) for v in rect) or x < area[0] or rect[1] < area[1]
                or x + rect[2] > area[0] + area[2] or rect[1] + rect[3] > area[1] + area[3]):
            continue
        normalized = {**relation, "side": side, "gapPx": gap, "align": "top"}
        return rect, copy.deepcopy(area), observed[relation["reference"]], normalized
    raise PresentationError("constraint_conflict",
        f"the beside placement cannot fit target rect {target} beside reference rect {anchor} "
        f"on {' or '.join(sides)} with gap {gap} in presentation area {area}; their current sizes are unchanged",
        next="resize a window or move the reference, then arrange again")
