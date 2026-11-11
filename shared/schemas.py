from enum import Enum

from pydantic import BaseModel, Field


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
    ts: int
    device_id: str
    child_id: str
    type: EventType
    subject: str = Field(max_length=253)  # tên app hoặc tên miền cấp hai, KHÔNG phải URL
    duration_sec: int = 0
    policy_id: int


class EventBatch(BaseModel):
    events: list[Event] = Field(max_length=500)


class AppRule(BaseModel):
    name: str
    sha256: str | None = None
    group: str | None = None


class Policy(BaseModel):
    version: int
    child_id: str
    quota_weekday_min: int = 90
    quota_weekend_min: int = 120
    schedule: list[list[bool]]  # 7 x 48, [thứ][khung 30 phút], thứ 0 = Thứ Hai
    group_budgets_min: dict[str, int] = {}
    app_rules: list[AppRule] = []
    app_mode: Action = Action.allow  # allow = danh sách chặn; block = danh sách cho phép
    category_actions: dict[Category, Action] = {}
    blocked_domains: list[str] = []
    allowed_domains: list[str] = []
    safesearch: bool = True
    offline_grace_days: int = 7
    rule_author: str = ""  # NT4: ai đặt luật


class SignedPolicy(BaseModel):
    policy: Policy
    sig: str  # HMAC-SHA256 hex của policy.model_dump_json()


class CommandKind(str, Enum):
    lock = "lock"
    unlock = "unlock"
    add_time = "add_time"


class Command(BaseModel):
    id: int
    kind: CommandKind
    minutes: int = 0


class Heartbeat(BaseModel):
    device_id: str
    agent_ts: int
    used_sec: int
    policy_version: int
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
