from decimal import Decimal
import json

from pydantic import BaseModel, Field, StrictInt, ValidationError
from sqlalchemy.orm import Session
from app.models.models import InventoryItem, PurchaseOrder
from app.services.llm import (
    LLMServiceError,
    generate_json_response,
    require_live_llm_response,
)


class InventoryAssessment(BaseModel):
    supplier_name: str = Field(min_length=1, max_length=200)
    total_cost: Decimal = Field(ge=0, le=Decimal("9999999999.99"), max_digits=12, decimal_places=2)
    reorder_quantities: dict[str, StrictInt]

class InventoryAgent:
    """
    AI-assisted inventory purchase-order draft generator.
    """
    async def monitor_and_order(self, db: Session, clinic_id: int):
        items = db.query(InventoryItem).filter(
            InventoryItem.clinic_id == clinic_id,
            InventoryItem.quantity < 50
        ).all()
        
        if not items:
            return None
            
        items_payload = [
            {"sku": item.sku, "name": item.name, "current_stock": float(item.quantity)}
            for item in items
        ]
        
        system_prompt = (
            "You are a dental supply chain procurement agent. Given a list of low-stock inventory items, "
            "determine the best supplier, estimate total cost based on current market rates, and formulate a purchase order. "
            "Return JSON ONLY with keys: 'supplier_name' (string), 'total_cost' (float), and 'reorder_quantities' (dict mapping SKU to integer)."
        )
        user_prompt = f"Low Stock Items: {json.dumps(items_payload)}"
        
        llm_response = require_live_llm_response(
            await generate_json_response(
                system_prompt,
                user_prompt,
                clinic_id=clinic_id,
                db=db,
                feature_name="agent_inventory_reorder",
            )
        )
        try:
            assessment = InventoryAssessment.model_validate(llm_response)
        except ValidationError as exc:
            raise LLMServiceError("Inventory assessment is invalid") from exc

        expected_skus = {item.sku for item in items}
        reorder_quantities = assessment.reorder_quantities
        if (
            set(reorder_quantities) != expected_skus
            or not assessment.supplier_name.strip()
            or any(quantity < 1 or quantity > 100_000 for quantity in reorder_quantities.values())
        ):
            raise LLMServiceError("Inventory assessment contains invalid reorder quantities")

        order_data = [
            {
                "sku": item.sku,
                "name": item.name,
                "order_qty": reorder_quantities[item.sku],
            }
            for item in items
        ]
            
        po = PurchaseOrder(
            clinic_id=clinic_id,
            supplier_name=assessment.supplier_name.strip(),
            items_json=json.dumps(order_data),
            total_cost=assessment.total_cost,
            status="Drafted"
        )
        db.add(po)
        db.commit()
        db.refresh(po)
        
        return po
