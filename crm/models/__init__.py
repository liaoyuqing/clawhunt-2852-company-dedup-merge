"""ORM 模型导出。"""
from crm.models.base import AuditMixin, Base, TenantMixin, UUIDPrimaryKeyMixin
from crm.models.company import Company
from crm.models.related import (
    Contact,
    Contract,
    Interaction,
    Lead,
    Membership,
    Opportunity,
    PaymentPlan,
)

# 合并时需要改指 company_id 的 7 张表（顺序即 preview 输出顺序）。
COMPANY_RELATED_MODELS = (
    Contact,
    Membership,
    Interaction,
    Lead,
    Opportunity,
    Contract,
    PaymentPlan,
)

__all__ = [
    "AuditMixin",
    "Base",
    "TenantMixin",
    "UUIDPrimaryKeyMixin",
    "Company",
    "Contact",
    "Contract",
    "Interaction",
    "Lead",
    "Membership",
    "Opportunity",
    "PaymentPlan",
    "COMPANY_RELATED_MODELS",
]
