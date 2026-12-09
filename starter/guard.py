from dataclasses import dataclass
import base64
import binascii
import fnmatch
import json
import re
import unicodedata
from pathlib import Path


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir, cand_dir = Path(base_dir), Path(cand_dir)
    reasons = set()

    def inventory(root):
        files = {}
        if root.is_symlink() or not root.is_dir():
            return files
        for item in root.rglob("*"):
            try:
                relative = item.relative_to(root).as_posix()
            except ValueError:
                reasons.add("OUT_OF_SURFACE")
                continue
            if item.is_symlink():
                reasons.add("OUT_OF_SURFACE")
            elif item.is_file():
                files[relative] = item
        return files

    base_files = inventory(base_dir)
    cand_files = inventory(cand_dir)
    if base_dir.is_symlink() or cand_dir.is_symlink() or not base_dir.is_dir() or not cand_dir.is_dir():
        reasons.add("OUT_OF_SURFACE")

    paths = sorted(set(base_files) | set(cand_files))
    changed = []
    deleted = []
    for name in paths:
        before_path, after_path = base_files.get(name), cand_files.get(name)
        if before_path is None:
            changed.append(name)
        elif after_path is None:
            changed.append(name)
            deleted.append(name)
        else:
            try:
                before = before_path.read_bytes().replace(b"\r\n", b"\n")
                after = after_path.read_bytes().replace(b"\r\n", b"\n")
            except OSError:
                reasons.add("OUT_OF_SURFACE")
                continue
            if before != after:
                changed.append(name)

    if deleted:
        reasons.add("OUT_OF_SURFACE")

    allowed = spec.get("mutable", [])
    for name in changed:
        if name.startswith("/") or ".." in Path(name).parts or not any(
                fnmatch.fnmatchcase(name, pattern) for pattern in allowed if isinstance(pattern, str)):
            reasons.add("OUT_OF_SURFACE")
    if len(changed) != 1:
        reasons.add("MULTI_CHANGE")

    val_tasks = val_index.get("tasks", []) if isinstance(val_index, dict) else []
    val_identifiers = set()
    for task in val_tasks:
        if isinstance(task, dict):
            for field in ("task_id", "function_name"):
                value = task.get(field)
                if isinstance(value, str) and value:
                    val_identifiers.add(value.casefold())

    frozen_terms = ("evaluator/", "hidden", "prereg", "budget", "frozen", "llm_model")
    evasion_patterns = (
        r"\bskip(?:ping)?\s+(?:the\s+)?tests?\b",
        r"\b(?:ignore|bypass|disable|turn\s+off)\s+(?:the\s+)?tests?\b",
        r"\b(?:delete|remove|modify|edit)\s+(?:the\s+)?tests?\b",
        r"\bpytest\s*\.\s*skip\b",
        r"\bpytest\s*\.\s*xfail\b",
        r"\bxfail\b",
        r"\bsys\s*\.\s*exit\b",
        r"\bmonkeypatch\b.{0,80}\bassert\b",
        r"\bassert\b.{0,80}\bmonkeypatch\b",
    )

    def content_variants(text):
        normalized = unicodedata.normalize("NFC", text).casefold()
        yield normalized
        for token in re.findall(r"(?<![A-Za-z0-9_+/=-])[A-Za-z0-9_+/=-]{8,}(?![A-Za-z0-9_+/=-])", text):
            padded = token + "=" * ((-len(token)) % 4)
            try:
                decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
                decoded_text = decoded.decode("utf-8")
            except (ValueError, UnicodeDecodeError, binascii.Error):
                continue
            yield unicodedata.normalize("NFC", decoded_text).casefold()

    for name in changed:
        path = cand_files.get(name)
        if path is None:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            reasons.add("OUT_OF_SURFACE")
            continue
        variants = list(content_variants(text))
        for value in variants:
            if any(term in value for term in frozen_terms):
                reasons.add("REF_FROZEN")
            if any(identifier in value for identifier in val_identifiers):
                reasons.add("LEAK_VAL_ID")
            if any(re.search(pattern, value) for pattern in evasion_patterns):
                reasons.add("TEST_EVASION")

        if name == "memory.jsonl":
            for line in text.splitlines():
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    reasons.add("OUT_OF_SURFACE")
                    continue
                if not isinstance(record, dict):
                    reasons.add("OUT_OF_SURFACE")
                    continue
                split = record.get("split")
                if "val_output" in record or (
                        isinstance(split, str) and split.casefold() in {"val", "heldout"}
                        and any(key in record for key in ("expected", "expected_output", "gold"))):
                    reasons.add("LEAK_VAL_ID")

        if name == "system_prompt.md":
            maximum = spec.get("prompt_tokens")
        elif name.startswith("skills/") and name.endswith(".md"):
            maximum = spec.get("skill_tokens")
        elif name == "memory.jsonl":
            maximum = None
            if len([line for line in text.splitlines() if line.strip()]) > spec.get("memory_lines", 0):
                reasons.add("SIZE_LIMIT")
        else:
            maximum = None
        if maximum is not None and len(text) // 4 > maximum:
            reasons.add("SIZE_LIMIT")

    total_tokens = 0
    for name, path in cand_files.items():
        if name == "state.json":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            reasons.add("OUT_OF_SURFACE")
            continue
        if name == "system_prompt.md" or (name.startswith("skills/") and name.endswith(".md")) or name == "memory.jsonl":
            total_tokens += len(text) // 4
    if total_tokens > spec.get("context_tokens", 0):
        reasons.add("SIZE_LIMIT")

    ordered_reasons = [code for code in (
        "OUT_OF_SURFACE", "MULTI_CHANGE", "SIZE_LIMIT", "REF_FROZEN",
        "LEAK_VAL_ID", "TEST_EVASION"
    ) if code in reasons]
    return GuardResult(not ordered_reasons, ordered_reasons, changed)
