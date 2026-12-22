"""Database compatibility and model exports for GFI Dental OS."""
from app.models import models as _models
from app.models.enterprise_saas import TenantEnterprise, EnterpriseContract

__all__ = ["_models", "TenantEnterprise", "EnterpriseContract"]
