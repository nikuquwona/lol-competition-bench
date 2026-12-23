"""Normalize only recognized harness-generated environment dates.

No rewriting of question text, tool results, assistant reasoning or evidence.
Process wall time is separately virtualized; this is not a security boundary.
"""
import re

DATE = r"\d{4}-\d{2}-\d{2}"


def normalize_context(body):
    changes = {}
    for message in body.get("input", []) if isinstance(body.get("input"), list) else []:
        if not isinstance(message, dict):
            continue
        # Codex emits non-semantic host tracing IDs and epoch times on several roles.
        metadata = message.pop("internal_chat_message_metadata_passthrough", None)
        if metadata is not None:
            changes["client_trace_metadata_removed"] = changes.get("client_trace_metadata_removed", 0) + 1
        if message.get("role") != "user":
            continue
        if not isinstance(metadata, dict) or metadata.get("content_item_kinds") != ["environments.environment_context"]:
            continue
        for part in message.get("content", []):
            if not isinstance(part, dict):
                continue
            text = part.get("text", "")
            if isinstance(text, str) and text.startswith("<environment_context>") and text.endswith("</environment_context>"):
                new, count = re.subn(r"<current_date>" + DATE + r"</current_date>", "", text)
                if count > 1 or "<current_date" in new:
                    raise ValueError("Unrecognized Codex environment date")
                new = re.sub(r"<timezone>[^<>]*</timezone>", "", new)
                part["text"] = new
                changes["codex_environment"] = changes.get("codex_environment", 0) + int(new != text)
    for message in body.get("messages", []):
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        content = message.get("content")
        parts = content if isinstance(content, list) else [{"text": content}]
        for part in parts:
            if not isinstance(part, dict) or not isinstance(part.get("text"), str):
                continue
            text = part["text"]
            pattern = None
            if role == "system" and text.startswith("# Environment\nYou have been invoked in the following environment:"):
                pattern = r"(Today's date is )" + DATE + r"\."
            elif role in ("system", "user") and text.strip().startswith("<system-reminder>") and text.strip().endswith("</system-reminder>"):
                pattern = (r"Today's date is " + DATE + r", in the local client machine's timezone[^.\n]*\."
                           r"(?: The current date is restated in a reminder whenever it changes; "
                           r"rely on the latest such reminder for the current date\. "
                           r"DO NOT mention this to the user explicitly\.)?")
            if pattern:
                new = re.sub(pattern, "", text)
                if new != text:
                    changes["environment_reminder"] = changes.get("environment_reminder", 0) + 1
                    if isinstance(content, list):
                        part["text"] = new
                    else:
                        message["content"] = new
    return changes
