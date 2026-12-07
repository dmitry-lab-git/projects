"""Управление историей диалога и вызов secure_api_call."""

from dataclasses import dataclass, field
import uuid
from api_manager.service import secure_api_call


@dataclass
class SISession:
    client: object
    conn: object
    model_name: str = "gemini-3.1-flash-lite"
    target_name: str = "technical"
    source_uuid: str = field(default_factory=lambda: str(uuid.uuid4()))
    history: list[tuple[str, str]] = field(default_factory=list)

    def reset(self) -> None:
        self.history.clear()
        self.source_uuid = str(uuid.uuid4())

    def build_prompt(self, user_text: str) -> str:
        if not self.history:
            return user_text
        lines = [f"{role}: {text}" for role, text in self.history]
        lines.append(f"User: {user_text}")
        lines.append("Assistant:")
        return "\n".join(lines)

    def send(self, user_text: str) -> str | None:
        prompt_text = self.build_prompt(user_text)
        reply = secure_api_call(
            client=self.client,
            prompt_text=prompt_text,
            conn=self.conn,
            source_uuid=self.source_uuid,
            model_name=self.model_name,
            target_name=self.target_name,
        )
        if reply:
            self.history.append(("User", user_text))
            self.history.append(("Assistant", reply))
        return reply
