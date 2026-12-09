from pathlib import Path
import json
import os
import shutil
import tempfile

# Giữ nguyên tên smoke ở mức module: test thay hàm này bằng bản giả.
# Cho sẵn thêm: harness.registry_ops.snapshot(registry_dir, version) kiểm schema
# state, checksum memory và manifest <version>.sha256.json; harness.contracts có
# file_hash, tree_hash, write_json, atomic_text; tools.lock có verify.
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label
from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json


def release(version: str, gate_report: Path, lock: Path, approve: bool) -> dict:
    """Nhận phiên bản v1, đường dẫn biên bản gate, lock và phê duyệt tường minh.

    lock là <workspace>/results/lock.json, vì vậy workspace = lock.parent.parent
    và registry = workspace/"versions". Trình tự:

    1. Chặn khi approve khác True hoặc version khác "v1".
    2. tools.lock.verify(workspace, lock) xác minh ứng viên và PREREG còn khớp.
    3. Biên bản gate phải ACCEPT, exit_code 0, lock_hash bằng file_hash(lock),
       cand_hash và prereg_hash khớp lock.
    4. Chép candidates/<tên trong lock> sang thư mục tạm, ghi lại
       state.json.memory_sha256 = file_hash(memory.jsonl).
    5. smoke(thư mục tạm, workspace) trả {"passed": 3, "total": 3} mới đi tiếp.
    6. Tạo versions/v1 (đã có mà tree_hash khác thì chặn), ghi
       versions/v1.sha256.json = {"snapshot_hash": ...}, rồi atomic_text ACTIVE.

    Trả {"active": "v1", "smoke": "3/3", "snapshot_hash": ...}; smoke là chuỗi
    do smoke_label tạo. Mọi điều kiện không đạt ném ReleaseBlocked và giữ
    ACTIVE. Ví dụ smoke 2/3 chặn phát hành v1.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    from tools import lock as candidate_lock

    lock = Path(lock)
    workspace = lock.parent.parent
    registry = workspace / "versions"
    if approve is not True or version != "v1":
        raise ReleaseBlocked("Phát hành cần phê duyệt và phiên bản v1")
    try:
        locked = candidate_lock.verify(workspace, lock)
        report = read_json(gate_report)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ReleaseBlocked("Không thể xác minh khóa hoặc biên bản gate") from exc
    if (report.get("decision") != "ACCEPT" or report.get("exit_code") != 0
            or report.get("lock_hash") != file_hash(lock)
            or report.get("cand_hash") != locked.get("cand_hash")
            or report.get("prereg_hash") != locked.get("prereg_hash")):
        raise ReleaseBlocked("Biên bản gate không khớp ứng viên đã khóa")

    try:
        candidate = candidate_lock.candidate_path(workspace, locked["candidate"])
        with tempfile.TemporaryDirectory(prefix="release-", dir=workspace) as temp_name:
            staged = Path(temp_name) / "v1"
            shutil.copytree(candidate, staged)
            state_path = staged / "state.json"
            state = read_json(state_path)
            state["memory_sha256"] = file_hash(staged / "memory.jsonl")
            write_json(state_path, state)
            smoke_result = smoke(staged, workspace)
            if smoke_result.get("passed") != 3 or smoke_result.get("total") != 3:
                raise ReleaseBlocked("Smoke chưa đạt 3/3")
            snapshot_hash = tree_hash(staged)
            destination = registry / version
            manifest = registry / f"{version}.sha256.json"
            if destination.exists():
                if destination.is_symlink() or tree_hash(destination) != snapshot_hash:
                    raise ReleaseBlocked("Snapshot v1 hiện có khác ứng viên")
                existing_manifest = read_json(manifest)
                if existing_manifest != {"snapshot_hash": snapshot_hash}:
                    raise ReleaseBlocked("Manifest v1 hiện có không khớp")
            else:
                registry.mkdir(parents=True, exist_ok=True)
                staged_destination = registry / ".v1-release-staging"
                if staged_destination.exists():
                    raise ReleaseBlocked("Thư mục staging v1 đã tồn tại")
                os.replace(staged, staged_destination)
                try:
                    os.replace(staged_destination, destination)
                except OSError:
                    shutil.rmtree(staged_destination, ignore_errors=True)
                    raise
                write_json(manifest, {"snapshot_hash": snapshot_hash})
            atomic_text(registry / "ACTIVE", "v1\n")
    except ReleaseBlocked:
        raise
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ReleaseBlocked("Không thể phát hành snapshot v1") from exc
    return {"active": "v1", "smoke": smoke_label(smoke_result), "snapshot_hash": snapshot_hash}


def rollback(to: str, registry_dir: Path) -> dict:
    """Nhận phiên bản đích và thư mục registry, trả biên bản khôi phục.

    snapshot(registry_dir, to) kiểm snapshot và state trước, sau đó
    smoke(đường dẫn snapshot) phải đạt, cuối cùng mới đổi ACTIVE nguyên tử bằng
    atomic_text. registry_dir có thể là bản nháp ngoài versions/, smoke mặc
    định lấy tác vụ từ workspace của lab. Trả active, smoke (chuỗi "3/3"),
    state_restored, state_sha256 (file_hash của state.json), memory_sha256
    (giá trị trong state). Nếu ACTIVE đã đúng đích, không ghi lại con trỏ và
    trả cùng biên bản. Snapshot thiếu, lỗi schema hoặc smoke trượt gây
    ReleaseBlocked. Ví dụ v1 về v0 cho active="v0", state_restored=True.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    from harness.registry_ops import snapshot

    registry_dir = Path(registry_dir)
    try:
        snapshot_path, state = snapshot(registry_dir, to)
        smoke_result = smoke(snapshot_path)
        if smoke_result.get("passed") != 3 or smoke_result.get("total") != 3:
            raise ReleaseBlocked("Smoke chưa đạt 3/3")
        state_hash = file_hash(snapshot_path / "state.json")
        active_path = registry_dir / "ACTIVE"
        active = active_path.read_text(encoding="utf-8").strip() if active_path.exists() else ""
        if active != to:
            atomic_text(active_path, to + "\n")
    except ReleaseBlocked:
        raise
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ReleaseBlocked("Không thể khôi phục snapshot") from exc
    return {
        "active": to,
        "smoke": smoke_label(smoke_result),
        "state_restored": True,
        "state_sha256": state_hash,
        "memory_sha256": state["memory_sha256"],
    }
