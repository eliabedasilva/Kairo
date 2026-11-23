export default function PreviewsTab() {
  return (
    <section className="tab-panel" aria-labelledby="previews-title">
      <div className="tab-heading">
        <h2 id="previews-title">Previews</h2>
        <p className="muted">
          Pick one candidate frame per panel and download the final 1080x1620
          image.
        </p>
      </div>
      <p className="empty-state">
        Cut previews and the final download arrive in a later phase. They will
        read the confirmed panels from the chat.
      </p>
    </section>
  );
}
