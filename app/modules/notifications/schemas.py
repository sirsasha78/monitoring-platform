from pydantic import BaseModel


class IncidentEventPayload(BaseModel):
    """Payload события инцидента из outbox/RMQ."""

    incident_id: int
    service_id: int
