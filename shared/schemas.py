import re
from enum import Enum

from pydantic import BaseModel, Field, field_validator

from .constants import ACCESS_TOKEN_TTL_SEC, SLOTS_PER_DAY

URL_CHARS = set("/:?#@\\")
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9-]{1,63}\.)+[a-z]{2,63}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def not_url(v: str) -> str:
    # NT2: subject chỉ là tên ứng dụng hoặc tên miền; ký tự của URL/đường dẫn tệp bị từ chối.
    if URL_CHARS & set(v):
        raise ValueError("subject phải là tên ứng dụng hoặc tên miền, không phải URL hay đường dẫn")
    return v


class EventType(str, Enum):
    app_start = "app_start"
    app_stop = "app_stop"
    domain_query = "domain_query"
    blocked_app = "blocked_app"
    blocked_domain = "blocked_domain"
    quota_warning = "quota_warning"
    locked = "locked"
    unlock_request = "unlock_request"
    override_granted = "override_granted"
    clock_tamper = "clock_tamper"  # đồng hồ máy bị chỉnh lệch so với monotonic/server
    agent_status = "agent_status"  # subject: uninstall | tray_missing | offline_fail_open


class Category(str, Enum):
    education = "education"
    entertainment = "entertainment"
    social = "social"
    games = "games"
    inappropriate = "inappropriate"
    uncategorized = "uncategorized"


class Action(str, Enum):
    allow = "allow"
    block = "block"


class Event(BaseModel):
    idem_key: str = Field(min_length=8, max_length=64)  # chống trùng khi đồng bộ lô
    ts: int = Field(ge=0)
    device_id: str
    child_id: str
    type: EventType
    subject: str = Field(max_length=253)  # tên app hoặc tên miền cấp hai, KHÔNG phải URL
    duration_sec: int = Field(0, ge=0, le=86400)
    policy_id: int = Field(ge=0)

    _subject = field_validator("subject")(not_url)


class EventBatch(BaseModel):
    events: list[Event] = Field(max_length=500)


class AppRule(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    sha256: str | None = None
    group: str | None = Field(None, max_length=64)

    @field_validator("sha256")
    @classmethod
    def _valid_sha256(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        v = v.strip().lower()
        if not SHA256_RE.match(v):
            raise ValueError("Mã băm SHA-256 phải gồm 64 ký tự 0-9, a-f")
        return v


class Policy(BaseModel):
    version: int = Field(ge=0)
    child_id: str
    quota_weekday_min: int = Field(90, ge=0, le=1440)
    quota_weekend_min: int = Field(120, ge=0, le=1440)
    schedule: list[list[bool]]  # 7 x 48, [thứ][khung 30 phút], thứ 0 = Thứ Hai
    group_budgets_min: dict[str, int] = {}
    app_rules: list[AppRule] = []
    app_mode: Action = Action.allow  # allow = danh sách chặn; block = danh sách cho phép
    category_actions: dict[Category, Action] = {}
    blocked_domains: list[str] = []
    allowed_domains: list[str] = []
    safesearch: bool = True
    offline_grace_days: int = Field(7, ge=1, le=30)
    rule_author: str = Field("", max_length=64)  # NT4: ai đặt luật

    @field_validator("schedule")
    @classmethod
    def _7x48(cls, v):
        if len(v) != 7 or any(len(day) != SLOTS_PER_DAY for day in v):
            raise ValueError("schedule phải là ma trận 7 x 48")
        return v

    @field_validator("blocked_domains", "allowed_domains")
    @classmethod
    def _valid_domains(cls, v: list[str]) -> list[str]:
        out = []
        for item in v:
            d = item.strip().lower().rstrip(".")
            if not d:
                continue
            if not DOMAIN_RE.match(d):
                raise ValueError(f"Tên miền không hợp lệ: {d[:80]}")
            out.append(d)
        return sorted(set(out))

    @field_validator("group_budgets_min")
    @classmethod
    def _valid_budgets(cls, v: dict[str, int]) -> dict[str, int]:
        for k, mins in v.items():
            if not k.strip() or not 0 <= mins <= 1440:
                raise ValueError(f"Ngân sách nhóm {k!r} phải từ 0 đến 1440 phút")
        return {k.strip(): mins for k, mins in v.items()}


class SignedPolicy(BaseModel):
    policy: Policy
    sig: str  # HMAC-SHA256 hex của policy.model_dump_json()


class CommandKind(str, Enum):
    lock = "lock"
    unlock = "unlock"
    add_time = "add_time"
    wipe = "wipe"  # xóa bộ đệm sự kiện trên agent ("Xóa toàn bộ dữ liệu của con tôi")


class Command(BaseModel):
    id: int
    kind: CommandKind
    minutes: int = 0


class Heartbeat(BaseModel):
    device_id: str
    agent_ts: int = Field(ge=0)
    used_sec: int = Field(ge=0, le=86400)
    bonus_sec: int = Field(0, ge=0, le=86400)  # giờ phụ huynh cho thêm hôm nay
    open_sec: int = Field(0, ge=0, le=86400)  # còn được mở ngoài lịch bao lâu
    policy_version: int = Field(ge=0)
    locked: bool = False


class HeartbeatReply(BaseModel):
    server_ts: int
    policy_version: int
    commands: list[Command] = []


class EnrollRequest(BaseModel):
    code: str
    fingerprint: str
    hostname: str


class TokenPair(BaseModel):
    device_id: str
    access_token: str
    refresh_token: str
    policy_key: str  # khóa HMAC xác thực chính sách
    expires_in: int = ACCESS_TOKEN_TTL_SEC  # giây sống của access_token


class RefreshRequest(BaseModel):
    refresh_token: str


class RequestKind(str, Enum):
    more_time = "more_time"
    unblock = "unblock"


class ChildRequestIn(BaseModel):
    kind: RequestKind
    subject: str = Field("", max_length=253)  # tên miền/ứng dụng khi kind = unblock
    note: str = Field("", max_length=200)

    _subject = field_validator("subject")(not_url)


class ChildRequestOut(BaseModel):
    id: int
    kind: RequestKind
    subject: str
    note: str
    status: str  # pending | granted | denied
    reply: str
