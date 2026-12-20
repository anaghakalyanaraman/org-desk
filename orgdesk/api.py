"""Small HTTP API: a health check for the deploy, and /ask for testing without Slack.

Run with: uvicorn orgdesk.api:app --reload
"""
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from orgdesk.service import OrgDesk

app = FastAPI(title="Org Desk")
desk = OrgDesk()


class AskRequest(BaseModel):
    user_id: str
    question: str


def check_api_key(x_api_key: str | None = Header(default=None)) -> None:
    expected = desk.settings.api_key
    if expected and x_api_key != expected:
        raise HTTPException(status_code=401, detail="Bad or missing X-API-Key")


@app.get("/health")
def health() -> dict:
    with desk.connect() as conn:
        docs = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
        chunks = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
    return {"status": "ok", "documents": docs, "chunks": chunks}


@app.post("/ask", dependencies=[Depends(check_api_key)])
def ask(req: AskRequest) -> dict:
    # /ask lets the caller pick any user_id, so it is a local testing tool.
    # Set API_KEY, and don't expose this port publicly when deployed.
    return desk.ask(req.user_id, req.question).to_dict()
