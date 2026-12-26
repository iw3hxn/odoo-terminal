"""What waits for the user: activities, messages and conversations. The counters at the top right in the browser."""

from __future__ import annotations

from ..i18n import tr
from ..rpc import Session
from ..values import clean
from .chatter import ChatScreen, InboxScreen, request_store


def fetch(session: Session) -> dict:
    """Activities per kind of document, the number of messages and the conversations with unread messages."""
    name = "systray_get_activities"
    if session.major < 19:
        store = session.jsonrpc("/mail/data", {name: True, "context": session.context}) or {}
    else:
        store = request_store(session, name, {})
    store = store.get("Store") or {}
    groups = store.get("activity_groups" if session.major >= 20 else "activityGroups") or []
    # as in the browser a channel only counts when the user is mentioned, and that is a message
    members = session.call("discuss.channel.member", "search_read", [
        ["partner_id", "=", session.info["partner_id"]], ["channel_id.channel_type", "in", ["chat", "group"]],
        ["mute_until_dt", "=", False]], ["channel_id", "message_unread_counter"])
    return {"activities": [group for group in groups if group.get("type") == "activity"],
            "messages": session.call("mail.message", "search_count", [["needaction", "=", True]]),
            "chats": {m["channel_id"][0]: (clean(m["channel_id"][1]), m["message_unread_counter"])
                      for m in members if m["channel_id"] and m["message_unread_counter"]}}


def unread(work: dict) -> int:
    """The number for the top line of the screen."""
    return (work.get("messages") or 0) + sum(number for _, number in (work.get("chats") or {}).values())


def news(old: dict, new: dict) -> str:
    """Tell what came in since the last time."""
    for key, (name, number) in new["chats"].items():
        if number > old["chats"].get(key, ("", 0))[1]:
            return tr("Nieuw bericht van {name}. ^D opent het.", name=name)
    return tr("Nieuw bericht in uw Postvak IN. ^D opent het.") if new["messages"] > old["messages"] else ""


def _states(late: int, today: int, planned: int) -> str:
    return ", ".join(text for number, text in (
        (late, tr("{number} te laat", number=late)), (today, tr("{number} vandaag", number=today)),
        (planned, tr("{number} gepland", number=planned))) if number)


def summary(work: dict) -> str:
    """One line for the main menu."""
    groups = work.get("activities") or []
    states = _states(*(sum(group[key] for group in groups) for key in ("overdue_count", "today_count", "planned_count")))
    parts = [tr("Activiteiten: {states}", states=states)] if states else []
    if number := unread(work):
        parts.append(tr("Nieuwe berichten: {number}", number=number))
    return "   ".join(parts)


def choose(app) -> None:
    """Choose what to work on, and open it."""
    work = app.work
    items: list = []
    if work.get("messages") or work.get("chats"):
        items.append((None, tr("Berichten")))
    if work.get("messages"):
        items.append((("inbox", 0), tr("Postvak IN: {number}", number=work["messages"])))
    items += [(("chat", key), f"{name}: {number}") for key, (name, number) in (work.get("chats") or {}).items()]
    if work.get("activities"):
        items.append((None, tr("Mijn activiteiten")))
        items += [(("activity", group["model"]), f"{clean(group['name'])}: " + _states(
            group["overdue_count"], group["today_count"], group["planned_count"])) for group in work["activities"]]
    if not items:
        app.say(tr("Er staat niets voor u open."), "good")
        return
    kind, key = app.choose(tr("Openstaand werk"), items) or ("", "")
    if kind == "inbox":
        app.push(InboxScreen(app))
    elif kind == "chat":
        app.push(ChatScreen(app, key, work["chats"][key][0]))
    elif kind == "activity":
        group = next(g for g in work["activities"] if g["model"] == key)
        field = "user_id" if key == "mail.activity" else "activity_ids.user_id"
        app.actions.run({
            "type": "ir.actions.act_window", "res_model": key, "views": [[False, "list"], [False, "form"]],
            "name": f"{clean(group['name'])}: {tr('Mijn activiteiten')}",
            "domain": [*(group.get("domain") or []), [field, "=", app.session.uid]]})
