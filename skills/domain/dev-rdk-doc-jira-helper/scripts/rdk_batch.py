"""Plan a reviewable batch, then submit only the unchanged, approved plan."""

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

from rdk_api import JiraError, issue_key
from rdk_duplicates import find_matches
from rdk_rules import grouped_drafts


# Keep receipts in the caller's workspace, scoped to this Jira origin.
LEDGER = Path.cwd() / ".rdk-jira"


def _digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _image(folder, ref, limit):
    # Only explicit local images under the document directory are eligible.
    path = Path(ref)
    if (PureWindowsPath(ref).anchor or ":" in ref or ".." in PureWindowsPath(ref).parts
            or re.search(r"[\x00-\x1f]", ref) or path.suffix.lower() not in {".png", ".jpg", ".jpeg"}):
        raise ValueError(f"Use a relative PNG/JPEG screenshot path under the document folder: {ref!r}")
    path = (folder / path).resolve(strict=True)
    if not path.is_relative_to(folder.resolve()) or not path.is_file():
        raise ValueError(f"Invalid or external screenshot: {ref!r}")
    if not limit:
        raise ValueError("MANUAL attachment uploads are unavailable for this account.")
    if path.stat().st_size > limit:
        raise ValueError(f"{ref!r} exceeds the upload limit of {limit} bytes.")
    data = path.read_bytes()
    png = ref.lower().endswith(".png")
    if not data.startswith(b"\x89PNG\r\n\x1a\n" if png else b"\xff\xd8\xff"):
        raise ValueError(f"Image content does not match its extension: {ref!r}")
    return data


def _files(folder, draft, limit):
    result = []
    for i, ref in enumerate(draft["screenshots"], 1):
        image = _image(folder, ref, limit)
        digest = hashlib.sha256(image).hexdigest()
        suffix = "png" if ref.lower().endswith(".png") else "jpg"
        result.append({"ref": ref, "sha256": digest, "size": len(image),
                       "name": f"screenshot-{i:02}-{digest[:12]}.{suffix}"})
    return result


def _missing(jira, key, item):
    remote = jira.get(f"issue/{issue_key(key)}", fields="summary,attachment")["fields"]
    if remote["summary"] != item["draft"]["summary"]:
        raise JiraError(f"{key} has changed. Reconcile the screenshots in Jira before resuming.")
    uploaded = {(x["filename"], x["size"]) for x in remote["attachment"]}
    return [f for f in item["files"] if (f["name"], f["size"]) not in uploaded]


def plan(records, folder, jira=None, context=None, only=None, ledger=LEDGER, *, receipts_only=False):
    """Do all validation and Jira reads before starting the first write."""
    drafts = grouped_drafts(records, list(context.versions) if context else None)
    if only and not set(only).issubset(range(1, len(drafts) + 1)):
        raise ValueError(f"Select draft numbers between 1 and {len(drafts)}.")
    items = []
    for index, (draft, sources) in enumerate(drafts, 1):
        if only and index not in only:
            continue
        files = _files(folder, draft, context.upload_limit if context else 419430400)
        item = dict(index=index, sources=sources, draft=draft, files=files, action="preview", matches=[], key=None)
        items.append(item)
        page = draft["description"].splitlines()[0]
        hosts = [urlsplit(s).hostname for s in page.split() if s.lower().startswith(("http:", "https:"))]
        if any(host and host.lower().rstrip(".").endswith(".invalid") for host in hosts):
            if receipts_only:
                raise JiraError("Example pages have no Jira receipts.")
            item["action"] = "example"
            continue
        if not context:
            continue
        item["payload"] = context.payload(draft)
        # The receipt stays usable after a directory or screenshot rename.
        content = [item["payload"], [f["sha256"] for f in files]]
        item["id"] = _digest([context.base, *content])
        receipt = ledger / (item["id"] + ".json")
        if not receipt.exists() and (ledger / (_digest(content) + ".json")).exists():
            raise JiraError(f"Draft {index} has an older unscoped receipt. Check the original server and Jira first.")
        if receipt.exists():
            state = json.loads(receipt.read_text(encoding="utf-8"))
            if not state.get("key"):
                raise JiraError(f"Unknown prior create outcome for draft {index}. Check Jira and {receipt}.")
            item["key"] = issue_key(state["key"])
            item["action"] = "done"
            if not state["done"]:
                item["remaining"] = _missing(jira, item["key"], item)
                if item["remaining"]:
                    item["action"] = "resume"
        elif receipts_only:
            raise JiraError(f"No receipt for draft {index} at this server. Check the workspace and selection.")
        else:
            item["matches"] = find_matches(jira, draft)
            exact = [m["key"] for m in item["matches"] if m["exact"]]
            item["action"] = "duplicate" if exact else "create"
    return items


def verify(records, folder, jira, context, only=None, ledger=LEDGER):
    """Compare only the issues named by local receipts. No search or write on failure."""
    items = plan(records, folder, jira, context, only, ledger, receipts_only=True)
    for item in items:
        key = item["key"]
        expected = item["payload"]["fields"]
        names = [*expected, "reporter"]
        if item["files"]:
            names.append("attachment")
        response = jira.get(f"issue/{key}", fields=",".join(names))
        actual = response["fields"]
        mismatch = []
        if response.get("key") != key or actual.get("reporter", {}).get("name") != context.user:
            mismatch.append("key/reporter")
        for name, value in expected.items():
            found = actual.get(name)
            if isinstance(value, list):
                equal = sorted(x["id"] for x in value) == sorted(str(x["id"]) for x in found or [])
            elif isinstance(value, dict):
                equal = isinstance(found, dict) and str(found.get("id")) == value["id"]
            else:
                equal = isinstance(found, str) and found.splitlines() == value.splitlines()
            if not equal:
                mismatch.append(name)
        uploaded = {(f["filename"], f["size"]) for f in actual.get("attachment", [])}
        if any((f["name"], f["size"]) not in uploaded for f in item["files"]):
            mismatch.append("attachment")
        if mismatch:
            raise JiraError(f"{key} read-back mismatch: {', '.join(mismatch)}. Check Jira, do not resubmit.")
        item["action"] = "verified"
        evidence = "及附件清单" if item["files"] else ""
        print(f"Verified {context.base}/browse/{key} · 草稿 {item['index']} · 已核对提单人、字段{evidence}")
    return items


def approval(context, items):
    """The code binds the Jira account, fields, files, actions and match list."""
    return _digest([context.base, context.user, items])[:16]


def _save(receipt, summary, key, done, *, reserve=False):
    text = json.dumps(dict(summary=summary, key=key, done=done), ensure_ascii=False, indent=2)
    if reserve:
        # Exclusive reservation prevents concurrent submissions of this draft.
        with receipt.open("x", encoding="utf-8") as fp:
            fp.write(text)
            fp.flush()
            os.fsync(fp.fileno())
    else:
        with tempfile.NamedTemporaryFile("w", delete=False, dir=receipt.parent, encoding="utf-8") as fp:
            fp.write(text)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(fp.name, receipt)


def submit(jira, context, items, folder, confirm, ledger=LEDGER):
    if not confirm or confirm != approval(context, items):
        raise ValueError("Review code mismatch. Run check and review the current batch again.")
    if any(i["action"] == "example" for i in items):
        raise ValueError("Example pages cannot be submitted. Replace .invalid URLs with actual pages.")
    for item in items:
        if item["action"] not in ("create", "resume"):
            continue
        ledger.mkdir(exist_ok=True, parents=True)
        receipt = ledger / (item["id"] + ".json")
        summary = item["draft"]["summary"]
        key = item["key"]
        if item["action"] == "create":
            _save(receipt, summary, None, False, reserve=True)
            try:
                key = jira.create(item["payload"])
            except JiraError as exc:
                if exc.status in (400, 401, 403, 404, 413, 422):
                    receipt.unlink()
                    raise
                raise JiraError(f"{exc} Unknown create outcome. Check Jira before retrying. {receipt}") from exc
            _save(receipt, summary, key, not item["files"])
            print(f"Created {context.base}/browse/{key}", flush=True)
        if item["files"]:
            missing = item["files"] if item["action"] == "create" else _missing(jira, key, item)
            if item["action"] == "resume" and missing != item["remaining"]:
                raise JiraError(f"Attachment list changed for {key}. Check and review again before uploading.")
            for f in missing:
                data = _image(folder, f["ref"], context.upload_limit)
                if hashlib.sha256(data).hexdigest() != f["sha256"]:
                    raise ValueError(f"Screenshot changed after review for {key}: {f['ref']}")
                print(f"Uploading {f['ref']} to {key}", flush=True)
                jira.attach(key, f["name"], data)
            _save(receipt, summary, key, True)
            print(f"Attachments complete for {key}", flush=True)
