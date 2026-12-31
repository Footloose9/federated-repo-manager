"""R322.5 — Hermes tool parity matrix: every Hermes/runner allowlisted tool name -> FU native status.

status: "native"  = Core/native_tools.NATIVE_TOOLS has an equal/better stdlib implementation;
        "partial" = native approximation exists (e.g. http_get vs web_extract) but not equal yet;
        "required" = FU native equivalent not built yet (currently depends on the external runner).
This matrix is the living backlog for R322.x: anything not "native" is a dependency to eliminate.
"""
NATIVE = {
    "read_file": ("native", "read_file"), "write_file": ("native", "write_file"),
    "search_files": ("native", "search_files"), "terminal": ("native", "terminal"),
    "patch": ("native", "patch"), "web_extract": ("partial", "http_get"),
    "browser_exec": ("required", None), "browser_vault": ("required", None),
    "clarify": ("required", None), "cronjob_manage": ("native", "cronjob_manage"),
    "delegate_task": ("required", None), "desktop_preview": ("required", None),
    "execute_code": ("native", "execute_code"), "kanban_comment": ("native", "kanban_comment"),
    "kanban_complete": ("native", "kanban_complete"), "kanban_create": ("native", "kanban_create"),
    "kanban_list": ("native", "kanban_list"), "kanban_show": ("native", "kanban_show"),
    "manage_connections": ("required", None), "memory": ("native", "memory"),
    "process_manage": ("native", "process_manage"), "session_search": ("native", "session_search"),
    "skill_manage": ("native", "skill_manage"), "skill_view": ("native", "skill_view"),
    "skills_list": ("native", "skills_list"), "todo_list": ("native", "todo_list"),
    "vision_analyze": ("required", None), "web_search": ("required", None),
}

def matrix(allowlist):
    return {n: {"status": NATIVE.get(n, ("required", None))[0], "native": NATIVE.get(n, ("required", None))[1]} for n in allowlist}

def summary(allowlist):
    m = matrix(allowlist); c = {}
    for v in m.values(): c[v["status"]] = c.get(v["status"], 0) + 1
    return {"total": len(m), "by_status": c, "native_pct": round(100.0 * c.get("native", 0) / max(1, len(m)), 1)}
