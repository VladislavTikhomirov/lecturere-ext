from pydantic import BaseModel, validator, ValidationError
from typing import List, Dict, Any

# Assuming the models are in api.models
from api.models import IngestionRequest

def validate_ingestion_schema(data: Dict[str, Any]) -> List[str]:
    errors = []
    try:
        IngestionRequest.parse_obj(data)
    except ValidationError as e:
        for error in e.errors():
            errors.append(f"Validation error at {'.'.join(str(loc) for loc in error['loc'])}: {error['msg']}")
    return errors
