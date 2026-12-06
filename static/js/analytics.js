document.addEventListener("DOMContentLoaded", async () => {
  if (typeof Chart === "undefined") return;

  Chart.defaults.font.family = "'Plus Jakarta Sans', 'Inter', sans-serif";
  Chart.defaults.color = "#64748B";

  // 1. Student / Faculty Personal Status Doughnut Chart
  const userCanvas = document.getElementById("userStatusChart");
  if (userCanvas) {
    const pending = Number(userCanvas.dataset.pending || 0);
    const progress = Number(userCanvas.dataset.progress || 0);
    const resolved = Number(userCanvas.dataset.resolved || 0);
    const rejected = Number(userCanvas.dataset.rejected || 0);
    const hasAny = pending + progress + resolved + rejected > 0;

    new Chart(userCanvas, {
      type: "doughnut",
      data: {
        labels: hasAny ? ["Pending", "In Progress", "Resolved", "Rejected"] : ["No Reports Yet"],
        datasets: [{
          data: hasAny ? [pending, progress, resolved, rejected] : [1],
          backgroundColor: hasAny
            ? ["#F59E0B", "#3B82F6", "#10B981", "#EC4899"]
            : ["#E2E8F0"],
          borderWidth: 3,
          borderColor: "#FFFFFF",
          hoverOffset: 6,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "66%",
        plugins: {
          legend: { position: "bottom", labels: { padding: 14, usePointStyle: true, font: { weight: "600" } } },
        },
      },
    });
  }

  // 2. Admin Analytics Charts (Dashboard + Full Analytics Page)
  const analyticsRoot = document.getElementById("analyticsChartsRoot");
  if (!analyticsRoot) return;

  const startDate = analyticsRoot.dataset.startDate || "";
  const endDate = analyticsRoot.dataset.endDate || "";
  const qs = new URLSearchParams();
  if (startDate) qs.set("start_date", startDate);
  if (endDate) qs.set("end_date", endDate);
  const apiUrl = `/admin/api/analytics-data${qs.toString() ? `?${qs.toString()}` : ""}`;

  try {
    const res = await fetch(apiUrl);
    if (!res.ok) return;
    const data = await res.json();

    // Complaints by Category
    const catCtx = document.getElementById("categoryChart");
    if (catCtx) {
      new Chart(catCtx, {
        type: "bar",
        data: {
          labels: data.by_category.labels,
          datasets: [{
            label: "Complaints",
            data: data.by_category.counts,
            backgroundColor: [
              "#4F46E5", "#06B6D4", "#7C3AED", "#3B82F6", "#A855F7",
              "#EC4899", "#10B981", "#0EA5E9", "#6366F1", "#14B8A6"
            ],
            borderRadius: 10,
            borderSkipped: false,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: "rgba(148,163,184,0.14)" } },
            x: { grid: { display: false } },
          },
        },
      });
    }

    // Status Breakdown
    const statusCtx = document.getElementById("statusChart");
    if (statusCtx) {
      new Chart(statusCtx, {
        type: "doughnut",
        data: {
          labels: data.by_status.labels,
          datasets: [{
            data: data.by_status.counts,
            backgroundColor: ["#F59E0B", "#7C3AED", "#3B82F6", "#06B6D4", "#10B981", "#EF4444"],
            borderWidth: 3,
            borderColor: "#FFFFFF",
            hoverOffset: 6,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "66%",
          plugins: {
            legend: { position: "bottom", labels: { padding: 12, usePointStyle: true } },
          },
        },
      });
    }

    // Monthly / Weekly Trend Line Chart with Toggle
    const trendCtx = document.getElementById("monthlyTrendChart");
    let trendChart = null;
    if (trendCtx) {
      const buildTrendConfig = (series) => ({
        labels: series.labels,
        datasets: [
          {
            label: "Submitted",
            data: series.submitted,
            borderColor: "#6366F1",
            backgroundColor: "rgba(99, 102, 241, 0.16)",
            fill: true,
            tension: 0.38,
            pointRadius: 5,
            pointBackgroundColor: "#6366F1",
          },
          {
            label: "Resolved",
            data: series.resolved,
            borderColor: "#06B6D4",
            backgroundColor: "rgba(6, 182, 212, 0.18)",
            fill: true,
            tension: 0.38,
            pointRadius: 5,
            pointBackgroundColor: "#06B6D4",
          },
        ],
      });

      trendChart = new Chart(trendCtx, {
        type: "line",
        data: buildTrendConfig(data.monthly_trends),
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: "top", labels: { usePointStyle: true } } },
          scales: {
            y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: "rgba(148,163,184,0.14)" } },
            x: { grid: { display: false } },
          },
        },
      });

      document.querySelectorAll("[data-trend-mode]").forEach((btn) => {
        btn.addEventListener("click", () => {
          document.querySelectorAll("[data-trend-mode]").forEach((b) => b.classList.remove("active"));
          btn.classList.add("active");
          const mode = btn.getAttribute("data-trend-mode");
          const targetSeries = mode === "weekly" ? data.weekly_trends : data.monthly_trends;
          trendChart.data = buildTrendConfig(targetSeries);
          trendChart.update();
        });
      });
    }

    // Most Reported Campus Locations (Horizontal Bar)
    const locCtx = document.getElementById("locationChart");
    if (locCtx && data.by_location) {
      new Chart(locCtx, {
        type: "bar",
        data: {
          labels: data.by_location.labels,
          datasets: [{
            label: "Reports",
            data: data.by_location.counts,
            backgroundColor: "rgba(124, 58, 237, 0.85)",
            borderRadius: 8,
          }],
        },
        options: {
          indexAxis: "y",
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            x: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: "rgba(148,163,184,0.14)" } },
            y: { grid: { display: false } },
          },
        },
      });
    }

    // Overdue vs On-Track vs Resolved Doughnut
    const overdueCtx = document.getElementById("overdueChart");
    if (overdueCtx && data.overdue_stats) {
      new Chart(overdueCtx, {
        type: "doughnut",
        data: {
          labels: ["Overdue Open", "On-Track Open", "Resolved"],
          datasets: [{
            data: [
              data.overdue_stats.overdue,
              data.overdue_stats.on_track,
              data.overdue_stats.resolved,
            ],
            backgroundColor: ["#EF4444", "#06B6D4", "#10B981"],
            borderWidth: 3,
            borderColor: "#FFFFFF",
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "65%",
          plugins: {
            legend: { position: "bottom", labels: { padding: 14, usePointStyle: true } },
          },
        },
      });
    }

    // Department-wise Complaint Statistics
    const deptCtx = document.getElementById("departmentChart");
    if (deptCtx) {
      new Chart(deptCtx, {
        type: "bar",
        data: {
          labels: data.by_department.labels,
          datasets: [
            { label: "On-Track Open", data: data.by_department.active, backgroundColor: "#6366F1", borderRadius: 6 },
            { label: "Overdue", data: data.by_department.overdue || [], backgroundColor: "#EF4444", borderRadius: 6 },
            { label: "Resolved", data: data.by_department.resolved, backgroundColor: "#06B6D4", borderRadius: 6 },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: "top", labels: { usePointStyle: true } } },
          scales: {
            x: { stacked: true, grid: { display: false } },
            y: { stacked: true, beginAtZero: true, ticks: { precision: 0 }, grid: { color: "rgba(148,163,184,0.14)" } },
          },
        },
      });
    }

    // Resolution Performance vs SLA Target
    const perfCtx = document.getElementById("resolutionPerfChart");
    if (perfCtx) {
      new Chart(perfCtx, {
        type: "bar",
        data: {
          labels: data.resolution_performance.labels,
          datasets: [
            { label: "Avg Resolution (hrs)", data: data.resolution_performance.avg_hours, backgroundColor: "#06B6D4", borderRadius: 8 },
            { label: "SLA Target (hrs)", data: data.resolution_performance.sla_hours, backgroundColor: "rgba(99, 102, 241, 0.25)", borderColor: "#6366F1", borderWidth: 1.5, borderRadius: 8 },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: "top", labels: { usePointStyle: true } } },
          scales: {
            y: { beginAtZero: true, grid: { color: "rgba(148,163,184,0.14)" } },
            x: { grid: { display: false } },
          },
        },
      });
    }
  } catch (err) {
    console.error("Failed to load analytics data:", err);
  }
});
