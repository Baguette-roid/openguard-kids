import csv
import re
from functools import cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from shared.constants import SLOTS_PER_DAY
from shared.schemas import Action, AppRule, Category, Policy, SignedPolicy

from ..db import get_db
from ..deps import audit, current_device, owned_child, parent_write
from ..labels import ACTION_NAMES, CATEGORY_NAMES, DAYS, slot_ranges
from ..models import Child, Device, PolicyRow, WebSession
from ..security import sign_policy

router = APIRouter(tags=["policy"])
CATEGORIES_CSV = Path(__file__).resolve().parents[3] / "data" / "categories.csv"
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9-]{1,63}\.)+[a-z]{2,63}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def default_policy(child: Child) -> Policy:
    # Mặc định cho trẻ 6–11 tuổi: dùng máy 07:00–21:00, chặn mạng xã hội (đa số yêu cầu ≥ 13 tuổi), trò chơi trực tuyến và nội dung không phù hợp.
    # Giữ khớp agent/ogk_agent/dns_filter.py: DEFAULT_CATEGORY_ACTIONS.
    day = [14 <= s < 42 for s in range(SLOTS_PER_DAY)]
    return Policy(version=0, child_id=str(child.id), schedule=[day[:] for _ in range(7)],
                  category_actions={Category.social: Action.block, Category.games: Action.block,
                                    Category.inappropriate: Action.block},
                  rule_author=child.parent.display_name)


def latest_policy(db: Session, child: Child) -> Policy:
    row = (db.query(PolicyRow).filter_by(child_id=child.id)
           .order_by(PolicyRow.version.desc()).first())
    return Policy.model_validate_json(row.body) if row else default_policy(child)


def _fmt(field: str, v) -> str:
    if field.startswith("quota"):
        return f"{v} phút"
    if isinstance(v, bool):
        return "Bật" if v else "Tắt"
    if isinstance(v, list):
        return ", ".join(x.name if isinstance(x, AppRule) else str(x) for x in v) or "(trống)"
    return str(v)


LABELS = {"quota_weekday_min": "Hạn mức ngày thường", "quota_weekend_min": "Hạn mức cuối tuần",
          "blocked_domains": "Tên miền luôn chặn", "allowed_domains": "Tên miền luôn cho phép",
          "app_rules": "Ứng dụng theo luật", "app_mode": "Chế độ lọc ứng dụng",
          "group_budgets_min": "Ngân sách nhóm ứng dụng", "offline_grace_days": "Số ngày dự phòng ngoại tuyến",
          "safesearch": "Tìm kiếm an toàn"}


def diff_policy(old: Policy, new: Policy) -> list[tuple[str, str, str]]:
    """Mỗi thay đổi -> (nhãn, giá trị cũ, giá trị mới), viết sao cho trẻ cũng đọc được."""
    out = []
    for d in range(7):
        if old.schedule[d] != new.schedule[d]:
            out.append((f"Lịch {DAYS[d]}", slot_ranges(old.schedule[d]), slot_ranges(new.schedule[d])))
    for c in Category:
        o, n = old.category_actions.get(c, Action.allow), new.category_actions.get(c, Action.allow)
        if o != n:
            out.append((f"Nhóm {CATEGORY_NAMES[c.value]}", ACTION_NAMES[o.value], ACTION_NAMES[n.value]))
    for field in Policy.model_fields:
        if field in ("version", "child_id", "rule_author", "schedule", "category_actions"):
            continue
        o, n = getattr(old, field), getattr(new, field)
        if o != n:
            out.append((LABELS.get(field, field), _fmt(field, o), _fmt(field, n)))
    return out


def save_policy(db: Session, request: Request, s: WebSession, child: Child, new: Policy) -> Policy:
    """Tăng version, lưu, ghi audit từng thay đổi. Caller commit."""
    old = latest_policy(db, child)
    new = new.model_copy(update={"version": old.version + 1, "child_id": str(child.id),
                                 "rule_author": s.parent.display_name})
    changes = diff_policy(old, new)
    if not changes:
        return old
    db.add(PolicyRow(child_id=child.id, version=new.version, body=new.model_dump_json()))
    for what, o, n in changes:
        audit(db, request, child.id, what, o, n, s=s)
    return new


@cache
def _categories() -> dict[str, str]:
    with open(CATEGORIES_CSV, encoding="utf-8") as f:
        return {r["domain"].strip().lower(): r["category"].strip() for r in csv.DictReader(f)}


def domain_category(domain: str) -> str:
    parts = domain.lower().split(".")
    for i in range(len(parts) - 1):
        if (cat := _categories().get(".".join(parts[i:]))) in CATEGORY_NAMES:
            return cat
    return "uncategorized"


def explain_block(policy: Policy, subject: str) -> str:
    """NT4: lý do chặn bằng lời cho trẻ."""
    s = subject.lower()
    in_app_rules = any(r.name.lower() == s for r in policy.app_rules)
    if policy.app_mode == Action.block and s.endswith(".exe") and not in_app_rules:
        return "Ứng dụng này chưa có trong danh sách ứng dụng được phép mở."
    if policy.app_mode == Action.allow and in_app_rules:
        return "Ứng dụng này nằm trong danh sách chưa được mở."
    if any(s == d or s.endswith("." + d) for d in policy.blocked_domains):
        return "Trang này nằm trong danh sách bố mẹ đã chặn."
    cat = domain_category(s)
    if policy.category_actions.get(Category(cat)) == Action.block:
        return f"Trang này thuộc nhóm {CATEGORY_NAMES[cat]}, nhóm đang tạm chặn cho em."
    return "Máy đang hết giờ hoặc ngoài giờ được dùng."


# ---- API ----

@router.get("/policy", response_model=SignedPolicy)
def get_policy(device: Device = Depends(current_device), db: Session = Depends(get_db)):
    return sign_policy(latest_policy(db, device.child), device.policy_key)


@router.put("/policy/{child_id}", response_model=Policy)
def put_policy(child_id: int, body: Policy, request: Request, s: WebSession = Depends(parent_write),
               db: Session = Depends(get_db)):
    child = owned_child(db, s, child_id)
    saved = save_policy(db, request, s, child, body)
    db.commit()
    return saved


def _domains(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        d = line.strip().lower().rstrip(".")
        if not d:
            continue
        if not DOMAIN_RE.match(d):
            raise HTTPException(400, f"Tên miền không hợp lệ: {d[:80]}. Chỉ nhập tên miền, ví dụ example.com.")
        out.append(d)
    return sorted(set(out))


BUDGET_GROUPS = ("games", "entertainment", "social")


@router.post("/policy/{child_id}/form")
async def policy_form(child_id: int, request: Request, s: WebSession = Depends(parent_write),
                      db: Session = Depends(get_db)):
    """Form "Lưu luật" trên dashboard -> cùng đường lưu với PUT /policy."""
    child = owned_child(db, s, child_id)
    f = await request.form()
    old = latest_policy(db, child)
    slots = {tuple(map(int, v.split("-"))) for v in f.getlist("slot") if re.fullmatch(r"\d-\d{1,2}", v)}
    keep = set(f.getlist("keep_app"))
    apps = [r for r in old.app_rules if r.name in keep]
    schedule = [[(d, s_) in slots for s_ in range(SLOTS_PER_DAY)] for d in range(7)]
    group_budgets = dict(old.group_budgets_min)
    try:
        rules = list(apps)
        if new_app := f.get("new_app", "").strip().lower():
            sha = f.get("new_sha", "").strip().lower() or None
            if sha and not SHA_RE.match(sha):
                raise HTTPException(400, "Mã băm SHA-256 phải gồm 64 ký tự 0-9, a-f.")
            group = f.get("new_app_group", "").strip().lower() or None
            rules.append(AppRule(name=new_app[:128], sha256=sha, group=group))
        for g_key in BUDGET_GROUPS:
            raw_g = f.get(f"budget-{g_key}", "").strip()
            if raw_g:
                group_budgets[g_key] = int(raw_g)
            elif f"budget-{g_key}" in f:
                group_budgets.pop(g_key, None)
        new = old.model_copy(update=dict(
            quota_weekday_min=int(f.get("quota_weekday_min", old.quota_weekday_min)),
            quota_weekend_min=int(f.get("quota_weekend_min", old.quota_weekend_min)),
            schedule=schedule,
            category_actions={c: Action(f.get(f"cat-{c.value}", "allow")) for c in Category},
            safesearch="safesearch" in f,
            app_mode=Action(f.get("app_mode", old.app_mode.value)),
            offline_grace_days=int(f.get("offline_grace_days", old.offline_grace_days)),
            group_budgets_min=group_budgets,
            blocked_domains=_domains(f.get("blocked_domains", "")),
            allowed_domains=_domains(f.get("allowed_domains", "")),
            app_rules=rules,
        ))
        new = Policy.model_validate(new.model_dump())  # chạy lại validator (quota 0–1440, lịch 7×48)
    except (ValueError, HTTPException) as e:  # lỗi kiểm tra của pydantic cũng là ValueError
        from .pages import rules_page  # pages đã import policy
        why = e.detail if isinstance(e, HTTPException) else (
            "Có ô chưa đúng. Hạn mức và giới hạn riêng từ 0 đến 1440 phút, giữ luật khi mất mạng từ 1 đến 30 ngày.")
        draft = {**old.model_dump(mode="json"), **{k: f[k] for k in (
            "quota_weekday_min", "quota_weekend_min", "offline_grace_days", "app_mode") if k in f},
            "schedule": schedule, "safesearch": "safesearch" in f,
            "category_actions": {c.value: f.get(f"cat-{c.value}", "allow") for c in Category},
            "group_budgets_min": {g: f.get(f"budget-{g}", "") for g in BUDGET_GROUPS},
            "blocked_domains": f.get("blocked_domains", "").splitlines(),
            "allowed_domains": f.get("allowed_domains", "").splitlines(),
            "app_rules": [r.model_dump(mode="json") for r in apps]}
        page = rules_page(request, s, db, draft, error=f"Chưa lưu được. {why}", typed=f)
        page.status_code = 400
        return page
    save_policy(db, request, s, child, new)
    db.commit()
    return RedirectResponse(f"/parent/rules?child={child.id}&saved=1", 303)
