const navToggle = document.querySelector(".nav-toggle");
const nav = document.querySelector(".nav");

if (navToggle && nav) {
  navToggle.addEventListener("click", () => {
    const isOpen = nav.classList.toggle("open");
    navToggle.setAttribute("aria-expanded", String(isOpen));
  });

  nav.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      nav.classList.remove("open");
      navToggle.setAttribute("aria-expanded", "false");
    });
  });
}

const form = document.querySelector("#serviceForm");
const status = document.querySelector("#formStatus");

if (form) {
  form.addEventListener("submit", (event) => {
    event.preventDefault();

    const data = Object.fromEntries(new FormData(form).entries());
    const requests = JSON.parse(localStorage.getItem("bardiaServiceRequests") || "[]");
    requests.push({ ...data, createdAt: new Date().toISOString() });
    localStorage.setItem("bardiaServiceRequests", JSON.stringify(requests, null, 2));

    status.textContent = "Request saved on this device ✅ Connect a real form service before public launch.";
    form.reset();
  });
}

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("./sw.js").catch(() => {
      // The site still works if service worker registration fails.
    });
  });
}
