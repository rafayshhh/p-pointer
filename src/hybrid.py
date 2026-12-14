"""Export explicit precision operations for the user-installed Photoshop UXP panel."""
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class PrecisionOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal["create_document", "create_group", "create_text", "rename_layer", "set_opacity", "translate_layer"]
    name: str = Field(default="", max_length=200)
    width: int | None = Field(default=None, ge=1, le=30000)
    height: int | None = Field(default=None, ge=1, le=30000)
    resolution: int = Field(default=72, ge=1, le=1200)
    contents: str = Field(default="", max_length=10000)
    font_size: float = Field(default=32, gt=0, le=1000, allow_inf_nan=False)
    layer_id: int | None = Field(default=None, gt=0)
    opacity: float = Field(default=100, ge=0, le=100, allow_inf_nan=False)
    dx: float = Field(default=0, ge=-30000, le=30000, allow_inf_nan=False)
    dy: float = Field(default=0, ge=-30000, le=30000, allow_inf_nan=False)

    @model_validator(mode="after")
    def required_fields(self):
        if self.operation == "create_document" and (self.width is None or self.height is None):
            raise ValueError("Document dimensions required")
        if self.operation in {"rename_layer", "set_opacity", "translate_layer"} and self.layer_id is None:
            raise ValueError("Explicit layer ID required")
        return self


class PrecisionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["hybrid_precision"] = "hybrid_precision"
    document_id: int | None = Field(default=None, gt=0)
    operations: list[PrecisionOperation] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def target(self):
        creates = [i for i, op in enumerate(self.operations) if op.operation == "create_document"]
        if creates not in ([], [0]): raise ValueError("Document creation must occur only once at the beginning")
        if not creates and self.document_id is None: raise ValueError("Existing document ID required")
        return self

    def export(self, path):
        # No automatic overwrite, no scripts or file-system commands in the plan.
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with Path(path).open("x", encoding="utf-8") as stream:
            stream.write(self.model_dump_json(indent=2))
