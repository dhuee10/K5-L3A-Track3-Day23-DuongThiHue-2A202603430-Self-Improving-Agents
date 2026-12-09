import json
import re
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if max_cards < 0:
        raise ValueError("max_cards không được âm")
    cards = []
    for cluster in clusters:
        if cluster.get("split") != "dev":
            raise ValueError("Chỉ chấp nhận cụm dev")
        if len(cards) >= min(3, max_cards):
            break
        events = []
        for evidence in cluster.get("evidence", []):
            event = evidence.get("event", {}) if isinstance(evidence, dict) else {}
            if not isinstance(event, dict):
                continue
            events.append({key: event[key] for key in ("suite", "passed", "attempt", "failed_tags")
                           if key in event})
        cards.append({
            "key": cluster.get("key", ""),
            "count": len(cluster.get("task_ids", [])),
            "events": events,
        })

    config_dir = Path(config_dir)
    config = {}
    for name in ("system_prompt.md", "memory.jsonl"):
        config[name] = (config_dir / name).read_text(encoding="utf-8")
    skills_dir = config_dir / "skills"
    if skills_dir.is_dir():
        for path in sorted(skills_dir.glob("*.md")):
            config[path.relative_to(config_dir).as_posix()] = path.read_text(encoding="utf-8")
    payload = json.dumps({"split": "dev", "cards": cards, "config": config},
                         ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return [
        {"role": "system", "content": "Improve the agent using only dev evidence and the supplied configuration. Return one valid proposal JSON object."},
        {"role": "user", "content": payload},
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    if out_dir.exists():
        raise ValueError("Thư mục ứng viên đã tồn tại")
    target = proposal.target_file
    if (proposal.change_type == "edit_prompt" and target != "system_prompt.md"
            or proposal.change_type == "add_memory" and target != "memory.jsonl"
            or proposal.change_type == "add_skill"
            and not re.fullmatch(r"skills/[\w-]+\.md", target)):
        raise ValueError("Đường dẫn đề xuất ngoài bề mặt")

    before_path = base_dir / target
    if proposal.change_type == "add_skill":
        if before_path.exists():
            raise ValueError("Skill đã tồn tại")
        before = ""
    else:
        before = before_path.read_text(encoding="utf-8")
    if proposal.change_type == "add_memory":
        lines = proposal.content.strip().splitlines()
        if not lines or len(lines) > 5 or any(not isinstance(json.loads(line), dict) for line in lines):
            raise ValueError("Memory cần từ 1 đến 5 đối tượng JSON")
        after = before + ("" if not before or before.endswith("\n") else "\n") + "\n".join(lines) + "\n"
    else:
        after = proposal.content
    if after == before:
        raise ValueError("Đề xuất không làm thay đổi nội dung")

    shutil.copytree(base_dir, out_dir)
    output_path = out_dir / target
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(after, encoding="utf-8", newline="\n")
    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
