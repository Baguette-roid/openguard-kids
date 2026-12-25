// Lịch tuần: giữ chuột và kéo để tô nhiều ô. Cảm ứng và bàn phím dùng checkbox gốc (chạm / phím cách).
const sched = document.getElementById("sched");
if (sched) {
  let paint = null; // trạng thái đang tô: true = được dùng, false = khóa
  let first = null, dragged = false;
  sched.addEventListener("pointerdown", (e) => {
    dragged = false;
    if (e.pointerType === "mouse" && e.button === 0 && e.target.matches("input")) [first, paint] = [e.target, !e.target.checked];
  });
  sched.addEventListener("pointerover", (e) => {
    if (paint === null || !e.target.matches("input") || (e.target === first && !dragged)) return;
    dragged = true;
    first.checked = e.target.checked = paint;
  });
  // Kéo rồi thả lại đúng ô đầu: trình duyệt vẫn phát click, chặn để ô không bị lật lại (detail 0 là phím cách).
  sched.addEventListener("click", (e) => { if (dragged && e.detail) e.preventDefault(); });
  addEventListener("pointerup", () => (paint = null));
}

// Đếm ngược hạn của mã ghép đôi.
const ttl = document.getElementById("ttl");
if (ttl) {
  let sec = +ttl.dataset.sec;
  const tick = () => {
    ttl.textContent = sec > 0
      ? `${String(Math.floor(sec / 60)).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`
      : "0:00 (đã hết hạn, hãy tạo mã mới)";
    if (sec-- > 0) setTimeout(tick, 1000);
  };
  tick();
}


// Đồng hồ bầu trời: hỏi lại server mỗi 30 giây để mặt trời/mặt trăng trôi mà không phải tải lại trang.
const sky = document.getElementById("sky");
if (sky) {
  const poll = async () => {
    if (document.hidden) return;
    try {
      const page = await fetch(location.pathname + location.search);
      const doc = new DOMParser().parseFromString(await page.text(), "text/html");
      const next = doc.getElementById("sky");
      if (!next) return page.redirected && location.reload(); // phiên hết hạn: về trang đăng nhập
      if (["asleep", "closed"].some((c) => next.classList.contains(c) !== sky.classList.contains(c))) return location.reload(); // hiện/ẩn gợi ý việc khác
      document.body.className = doc.body.className;
      sky.className = next.className;
      sky.style.setProperty("--p", next.style.getPropertyValue("--p"));
      sky.querySelector(".land").setAttribute("aria-label", next.querySelector(".land").getAttribute("aria-label"));
      sky.querySelector(".owl").setAttribute("class", next.querySelector(".owl").getAttribute("class"));
      for (const part of [".sky-text", ".bubble"]) sky.querySelector(part)?.replaceWith(next.querySelector(part));
      for (const part of [".controls", ".cmd-note"]) {
        const old = document.querySelector(part);
        if (old && !old.contains(document.activeElement)) old.replaceWith(doc.querySelector(part));
      }
    } catch {} // mất mạng: giữ số cũ, lần sau hỏi lại
  };
  setInterval(poll, 30000);
  if (location.search.includes("saved")) setTimeout(poll, 4000); // vừa gửi lệnh: máy của con trả lời sau vài giây
}

// Cú mèo: mắt nhìn theo con trỏ, chạm vào thì nhún.
const owl = document.querySelector(".perch .owl");
if (owl && !matchMedia("(prefers-reduced-motion:reduce)").matches) {
  addEventListener("pointermove", (e) => {
    const r = owl.getBoundingClientRect();
    const a = Math.atan2(e.clientY - r.top - r.height * 0.42, e.clientX - r.left - r.width / 2);
    owl.style.setProperty("--ex", `${8 * Math.cos(a)}px`);
    owl.style.setProperty("--ey", `${7 * Math.sin(a)}px`);
  }, { passive: true });
  owl.addEventListener("click", () => owl.querySelector(".owl-body").animate(
    [{ transform: "none" }, { transform: "scale(1.06,.9)", offset: 0.2 }, { transform: "translateY(-34px) scale(.96,1.05)", offset: 0.5 },
     { transform: "scale(1.05,.93)", offset: 0.8 }, { transform: "none" }], { duration: 620, easing: "ease-out" }));
}

// Hỏi lại trước thao tác khó hoàn tác.
for (const form of document.querySelectorAll("form[data-confirm]"))
  form.addEventListener("submit", (e) => { if (!confirm(form.dataset.confirm)) e.preventDefault(); });

// Trang Luật: rời đi khi còn thay đổi chưa lưu thì trình duyệt hỏi lại.
const rules = document.getElementById("rules");
if (rules) {
  const snap = () => new URLSearchParams(new FormData(rules)).toString();
  let saved = document.querySelector("[role=alert]") ? "" : snap(); // lưu lỗi: nội dung đang hiện là bản chưa lưu
  rules.addEventListener("submit", () => (saved = null));
  addEventListener("beforeunload", (e) => { if (saved !== null && saved !== snap()) e.preventDefault(); });
}
