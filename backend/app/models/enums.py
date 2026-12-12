from enum import Enum


class UserRole(str, Enum):
    CUSTOMER = "customer"
    AGENT = "agent"
    TEAM_LEAD = "team_lead"
    ADMIN = "admin"


class TicketCategory(str, Enum):
    BILLING = "billing"
    TECHNICAL = "technical"
    ACCOUNT = "account"
    FEATURE_REQUEST = "feature_request"
    BUG = "bug"
    GENERAL = "general"


class TicketPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class TicketStatus(str, Enum):
    NEW = "new"
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    WAITING_ON_CUSTOMER = "waiting_on_customer"
    RESOLVED = "resolved"
    CLOSED = "closed"


class AssignmentType(str, Enum):
    MANUAL = "manual"
    ROUND_ROBIN = "round_robin"
    CLAIM = "claim"


class NotificationType(str, Enum):
    NEW_TICKET = "new_ticket"
    TICKET_ASSIGNED = "ticket_assigned"
    CUSTOMER_REPLY = "customer_reply"
    AGENT_REPLY = "agent_reply"
    SLA_BREACH = "sla_breach"


class SentimentType(str, Enum):
    ANGRY = "angry"
    FRUSTRATED = "frustrated"
    NEUTRAL = "neutral"
    POSITIVE = "positive"
