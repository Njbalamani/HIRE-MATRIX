document.addEventListener("DOMContentLoaded", () => {
  const mount = document.querySelector("[data-match-gauge]");
  if (!mount || !window.React || !window.ReactDOM) return;
  const score = Number(mount.dataset.score || 0);
  const e = window.React.createElement;
  const color = score >= 75 ? "#4ade80" : score >= 50 ? "#d4af37" : "#fb7185";

  function Gauge() {
    return e("div", { className: "score-hero" },
      e("div", {
        style: {
          width: "148px", height: "148px", borderRadius: "50%",
          background: `conic-gradient(${color} ${score * 1.5}deg, rgba(255,255,255,0.08) 0deg)`,
          display: "grid", placeItems: "center", boxShadow: "0 0 34px rgba(212,175,55,0.18)"
        }
      }, e("div", {
        style: {
          width: "116px", height: "116px", borderRadius: "50%", background: "#0b1120",
          display: "grid", placeItems: "center", textAlign: "center"
        }
      }, e("div", null,
        e("strong", { style: { color: "#fff", fontSize: "2rem", display: "block" } }, `${score}%`),
        e("span", { style: { color: "#8291a8", fontSize: "0.72rem" } }, "match signal")
      ))),
      e("div", null,
        e("h3", null, "Explainable alignment"),
        e("p", { className: "muted", style: { marginBottom: "8px" } },
          "This React gauge visualizes evidence coverage only. It is not a hiring decision."
        )
      )
    );
  }

  window.ReactDOM.createRoot(mount).render(e(Gauge));
});
