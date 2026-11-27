document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.querySelector("[data-nav-toggle]");
  const links = document.querySelector("[data-nav-links]");
  if (toggle && links) {
    toggle.addEventListener("click", () => links.classList.toggle("is-open"));
  }

  if (window.gsap) {
    window.gsap.from(".page-heading, .hero-copy, .hero-visual, .card", {
      y: 18,
      opacity: 0,
      duration: 0.55,
      stagger: 0.06,
      ease: "power2.out"
    });
  }

  document.querySelectorAll("canvas[data-chart]").forEach((canvas) => {
    if (!window.Chart) return;
    const type = canvas.dataset.chart || "line";
    let labels = [];
    let values = [];
    try {
      labels = JSON.parse(canvas.dataset.labels || "[]");
      values = JSON.parse(canvas.dataset.values || "[]");
    } catch (error) {
      labels = [];
      values = [];
    }
    new window.Chart(canvas.getContext("2d"), {
      type,
      data: {
        labels,
        datasets: [{
          label: canvas.dataset.label || "Count",
          data: values,
          borderColor: "#d4af37",
          backgroundColor: "rgba(212, 175, 55, 0.18)",
          pointBackgroundColor: "#f2d675",
          borderRadius: 8,
          tension: 0.35,
          fill: type === "line"
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { labels: { color: "#c8d2e0" } } },
        scales: {
          x: { ticks: { color: "#8291a8" }, grid: { color: "rgba(200,210,224,0.08)" } },
          y: { beginAtZero: true, ticks: { color: "#8291a8", precision: 0 }, grid: { color: "rgba(200,210,224,0.08)" } }
        }
      }
    });
  });
});
