class SessionService:
    def __init__(self, graph, checkpointer, repository):
        self.graph = graph
        self.checkpointer = checkpointer
        self.repository = repository

    async def state(self, session_id):
        snapshot = await self.graph.aget_state(
            {"configurable": {"thread_id": session_id}}
        )
        return snapshot.values or None

    async def history(self, session_id):
        state = await self.state(session_id)
        if state is None:
            return None
        names = {"human": "user", "ai": "assistant"}
        return {
            "session_id": session_id,
            "messages": [
                {"role": names.get(m.type, m.type), "content": m.content,
                 "commerce": m.additional_kwargs.get("commerce") if m.type == "ai" else None}
                for m in state.get("messages", [])
            ],
            "requirements": list(state.get("requirements", {}).values()),
            "warnings": state.get("warnings", []),
        }

    async def delete(self, session_id):
        checkpoint = await self.checkpointer.aget_tuple(
            {"configurable": {"thread_id": session_id}}
        )
        if checkpoint is not None:
            await self.checkpointer.adelete_thread(session_id)
        index_deleted = await self.repository.delete(session_id)
        return checkpoint is not None or index_deleted

    async def backfill(self):
        indexed = {r["session_id"] for r in await self.repository.list()}
        missing = set()
        # Exhaust alist before aget_state: the SQLite saver holds its lock while iterating.
        async for checkpoint in self.checkpointer.alist(None):
            config = checkpoint.config["configurable"]
            sid = config["thread_id"]
            if config.get("checkpoint_ns", "") == "" and sid not in indexed:
                missing.add(sid)
        for sid in sorted(missing):
            state = await self.state(sid)
            if state is None:
                continue
            first = next(
                (m.content for m in state.get("messages", [])
                 if m.type == "human" and isinstance(m.content, str)), ""
            )
            await self.repository.import_record(sid, " ".join(first.split())[:80] or "历史会话")
