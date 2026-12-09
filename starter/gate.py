# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci
from math import comb


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    try:
        tasks = lock["tasks"]
        if not isinstance(tasks, dict) or not tasks:
            raise ValueError("Khóa thiếu danh sách tác vụ")
        expected_ids = set(tasks)
        branches = (("v0", base, lock["base_hash"]), ("v1", cand, lock["cand_hash"]))
        normalized = []
        for version, rows, config_hash in branches:
            by_id = {}
            for raw in rows:
                trace = TraceRow.from_dict(raw).to_dict()
                task_id = trace["task_id"]
                if task_id in by_id:
                    raise ValueError("Tác vụ bị trùng")
                by_id[task_id] = trace
            if set(by_id) != expected_ids:
                raise ValueError("Tập task_id khác khóa")
            for task_id, row in by_id.items():
                task = tasks[task_id]
                if (row["split"] != "val" or row["version"] != version
                        or row["config_hash"] != config_hash
                        or row["task_hash"] != task["sha256"]
                        or row["family"] != task["family"]
                        or row["protected"] is not task["protected"]
                        or row["evaluator_hash"] != lock["evaluator_hash"]
                        or row["budget_hash"] != lock["budget_hash"]
                        or row["lock_hash"] != lock["lock_hash"]):
                    raise ValueError("Metadata trace khác khóa")
                call_ids = row["usage"].get("call_ids")
                if (not isinstance(call_ids, list) or not 1 <= len(call_ids) <= 3
                        or any(not isinstance(item, str) or not item for item in call_ids)
                        or len(set(call_ids)) != len(call_ids)):
                    raise ValueError("call_ids không hợp lệ")
            normalized.append(by_id)

        base_by_id, cand_by_id = normalized
        tuples = {
            (row["mode"], row["model"], row["seed"], row["run_id"])
            for rows in normalized for row in rows.values()
        }
        if len(tuples) != 1:
            raise ValueError("Điều kiện chạy không khớp giữa các nhánh")
        for index, task_id in enumerate(sorted(expected_ids)):
            expected_v0 = 2 * index if index % 2 == 0 else 2 * index + 1
            expected_v1 = expected_v0 + 1 if index % 2 == 0 else expected_v0 - 1
            if (base_by_id[task_id]["pair_order"] != expected_v0
                    or cand_by_id[task_id]["pair_order"] != expected_v1):
                raise ValueError("pair_order không hợp lệ")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        if isinstance(exc, EvidenceError):
            raise
        raise EvidenceError(str(exc)) from exc


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    base_by_id = {row["task_id"]: row for row in base}
    cand_by_id = {row["task_id"]: row for row in cand}
    if len(base_by_id) != len(base) or len(cand_by_id) != len(cand) or set(base_by_id) != set(cand_by_id):
        raise EvidenceError("Không thể ghép trace có task_id thiếu hoặc trùng")
    n11 = b = c = n00 = c_protected = 0
    flips = []
    for task_id in sorted(base_by_id):
        before, after = base_by_id[task_id], cand_by_id[task_id]
        if before["passed"] and after["passed"]:
            n11 += 1
        elif not before["passed"] and after["passed"]:
            b += 1
            flips.append({"task_id": task_id, "family": after.get("family", before.get("family")),
                          "direction": "b", "protected": task_id in protected})
        elif before["passed"] and not after["passed"]:
            c += 1
            c_protected += int(task_id in protected)
            flips.append({"task_id": task_id, "family": after.get("family", before.get("family")),
                          "direction": "c", "protected": task_id in protected})
        else:
            n00 += 1
    return {"n11": n11, "b": b, "c": c, "n00": n00,
            "c_protected": c_protected, "flips": flips}


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if type(b) is not int or type(c) is not int or b < 0 or c < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    tail = min(b, c)
    probability = 2 * sum(comb(m, i) for i in range(tail + 1)) / (2 ** m)
    return min(1.0, probability)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons = []
    gain = stats["b"] - stats["c"]
    if gain < prereg["min_net_gain"]:
        reasons.append(f"Mức tăng ròng {gain} nhỏ hơn ngưỡng {prereg['min_net_gain']}.")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng {stats['c']} vượt ngưỡng {prereg['max_broken']}.")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append("Ứng viên làm hỏng tác vụ protected.")
    if stats["critical"] > prereg["max_critical"]:
        reasons.append("Số lỗi critical vượt ngưỡng.")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append("Mức tăng token vượt ngưỡng.")
    if prereg["require_significance"] and stats["p_value"] > prereg["alpha"]:
        reasons.append("Kết quả không đạt mức ý nghĩa thống kê đã đăng ký.")
    return ("REJECT", reasons) if reasons else ("ACCEPT", [])
