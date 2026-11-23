export default function ChatTab() {
  return (
    <section className="tab-panel" aria-labelledby="chat-title">
      <div className="tab-heading">
        <h2 id="chat-title">Chat</h2>
        <p className="muted">
          Upload one video, transcribe it, and review the transcript, cuts, and
          panels with the team.
        </p>
      </div>
      <p className="empty-state">
        The chat flow arrives in the next phase. The active video and its
        transcript will live here.
      </p>
    </section>
  );
}
