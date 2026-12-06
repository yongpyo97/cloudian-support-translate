// 사용법 예시 애니메이션. 구조는 bills 사용법과 같다: 화면에 보이면 반복, 단계 번호를 누르면 그 단계부터 다시.
(() => {
  // 관리 화면에서 '어두운 화면'으로 바꿔 둔 테마를 이어받는다 (console-layout.js와 같은 키)
  try {
    const saved = sessionStorage.getItem("cloudian-preview-session-theme");
    if (saved === "light" || saved === "dark") document.documentElement.dataset.theme = saved;
  } catch { /* 저장소를 못 쓰면 시스템 테마 */ }

  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const phone = () => matchMedia("(max-width:760px)").matches;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const $ = (root, sel) => root.querySelector(sel), $$ = (root, sel) => [...root.querySelectorAll(sel)];

  const seen = new IntersectionObserver((es) => es.forEach((e) => e.isIntersecting && (e.target.classList.add("in"), seen.unobserve(e.target))), { threshold: .15 });
  $$(document, ".reveal").forEach((el) => seen.observe(el));

  // 움직임 줄이기에서도 단계는 순서대로 진행하고, 움직임만 없앤다.
  function demo(id, play) {
    const root = document.getElementById(id), steps = $$(document, `.steps[data-for="${id}"] li`);
    let run = null;
    const loop = async (token) => {
      root.classList.toggle("ff", token.skipTo > 0);
      do {
        const ctx = {
          root,
          step: (n) => {
            steps.forEach((li, i) => li.classList.toggle("on", i === n));
            if (token.skipTo && n >= token.skipTo) { token.skipTo = 0; void root.offsetWidth; root.classList.remove("ff"); }
          },
          wait: async (ms) => { await sleep(token.skipTo ? 0 : ms); if (token.stop) throw token; },
        };
        try { await play(ctx); } catch (e) { if (e !== token) throw e; return; }
        await sleep(2200);
      } while (!token.stop);
    };
    const start = (skipTo = 0) => { if (run) run.stop = true; run = { stop: false, skipTo }; loop(run); };
    steps.forEach((li, i) => {
      li.tabIndex = 0; li.setAttribute("role", "button"); li.title = "이 단계부터 다시 보기";
      li.onclick = () => start(i);
      li.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); start(i); } };
    });
    new IntersectionObserver(([e]) => {
      if (e.isIntersecting && !run) start();
      else if (!e.isIntersecting && run) { run.stop = true; run = null; }
    }, { threshold: .4 }).observe(root);
  }

  // 가짜 포인터를 요소 위로 옮기고 누른다
  async function pointAt(ctx, el, click = true) {
    const c = $(ctx.root, ".cursor"), r = ctx.root.getBoundingClientRect(), b = el.getBoundingClientRect();
    c.classList.add("show");
    c.style.transform = `translate(${b.left - r.left + b.width / 2}px, ${b.top - r.top + b.height / 2}px)`;
    await ctx.wait(750);
    if (click) { c.classList.remove("click"); void c.offsetWidth; c.classList.add("click"); el.classList.add("press"); await ctx.wait(160); el.classList.remove("press"); }
  }
  const hidePointer = (ctx) => $(ctx.root, ".cursor").classList.remove("show");
  const show = (el, on = true) => el.classList.toggle("hide", !on);

  async function type(ctx, field, text, { mask = false, speed = 90 } = {}) {
    const v = $(field, ".v"); field.classList.add("focus"); v.textContent = "";
    let typed = "";
    for (const ch of text) { typed += ch; v.textContent = mask ? "•".repeat(typed.length) : typed; await ctx.wait(speed); }
    await ctx.wait(250); field.classList.remove("focus");
  }
  function pick(field, text) { $(field, ".v").textContent = text; field.classList.remove("flash"); void field.offsetWidth; field.classList.add("flash"); }

  demo("s-accounts", async (ctx) => {
    const { root, wait, step } = ctx, form = $(root, ".mock-form"), added = $(root, ".added"), res = $(root, "[data-result]");
    const f = (k) => $(root, `[data-f="${k}"]`);
    $$(root, ".field .v").forEach((v) => (v.textContent = "")); show(form, false); show(res, false); added.classList.remove("show");
    $(root, ".mock-head small").textContent = "0개"; hidePointer(ctx);
    step(0); await wait(500); await pointAt(ctx, $(root, "[data-open]"));
    show(form); await wait(400);
    step(1);
    await pointAt(ctx, f("mail"), false); await type(ctx, f("mail"), "support@example.com", { speed: 60 });
    await pointAt(ctx, f("pw"), false); await type(ctx, f("pw"), "app-password", { mask: true, speed: 60 });
    await pointAt(ctx, f("imap"), false); await type(ctx, f("imap"), "imap.example.com", { speed: 60 });
    step(2); await pointAt(ctx, $(root, "[data-test]")); show(res); await wait(1400);
    step(3); await pointAt(ctx, $(root, "[data-save]"));
    show(form, false); hidePointer(ctx); await wait(300);
    $(root, ".mock-head small").textContent = "1개"; added.classList.add("show"); await wait(2400);
  });

  demo("s-model", async (ctx) => {
    const { root, wait, step } = ctx, code = $(root, ".device-code"), dc = $(root, "[data-dc]"), res = $(root, "[data-result]");
    const f = (k) => $(root, `[data-f="${k}"]`);
    show(code, false); code.classList.remove("ok"); dc.textContent = "ChatGPT에서 이 인증 코드를 입력하세요.";
    $(f("svc"), ".v").textContent = "선택하지 않음"; $(f("recv"), ".v").textContent = "모델 선택"; show(res, false); hidePointer(ctx);
    step(0); await wait(500); await pointAt(ctx, $(root, "[data-connect]"));
    show(code); await wait(900);
    step(1); await pointAt(ctx, $(root, ".dc-link")); hidePointer(ctx); await wait(900);
    code.classList.add("ok"); dc.textContent = "ChatGPT 계정을 연결했습니다."; await wait(1200);
    step(2); await pointAt(ctx, f("svc")); pick(f("svc"), "ChatGPT 계정 (Codex)"); await wait(600);
    await pointAt(ctx, f("recv")); pick(f("recv"), "Codex 기본 모델"); await wait(600);
    step(3); await pointAt(ctx, $(root, "[data-save]")); hidePointer(ctx); show(res); await wait(2400);
  });

  demo("s-tg", async (ctx) => {
    const { root, wait, step } = ctx, res = $(root, "[data-result]");
    const f = (k) => $(root, `[data-f="${k}"]`);
    $(f("token"), ".v").textContent = ""; $(f("chat"), ".v").textContent = "채팅 선택"; $(f("id"), ".v").textContent = ""; show(res, false); hidePointer(ctx);
    step(0); await wait(500); await pointAt(ctx, f("token"), false); await type(ctx, f("token"), "8123456789:AAH", { mask: true, speed: 70 });
    step(1); await pointAt(ctx, $(root, "[data-discover]")); await wait(500);
    await pointAt(ctx, f("chat")); pick(f("chat"), "지원팀 알림 · 523004417"); pick(f("id"), "523004417"); await wait(900);
    step(2); await pointAt(ctx, $(root, "[data-test]")); show(res); await wait(1400);
    step(3); await pointAt(ctx, $(root, "[data-save]")); hidePointer(ctx);
    res.textContent = "변경을 저장했습니다."; await wait(2000); res.textContent = "텔레그램 연결 확인 · 지원팀 알림";
  });

  demo("s-start", async (ctx) => {
    const { root, wait, step } = ctx, btn = $(root, "[data-run]"), st = $(root, "[data-state]"), last = $(root, "[data-last]"), count = $(root, "[data-count]");
    const tick = (el, text) => { el.textContent = text; el.classList.remove("tick"); void el.offsetWidth; el.classList.add("tick"); };
    btn.textContent = "봇 시작"; st.textContent = "설정 필요"; st.dataset.running = "false"; last.textContent = "확인 기록 없음"; count.textContent = "0 / 1개"; hidePointer(ctx);
    step(0); await wait(1400);
    step(1); await pointAt(ctx, btn); hidePointer(ctx); btn.textContent = "일시 정지";
    step(2); st.dataset.running = "true"; tick(st, "메일 확인 중"); await wait(1400);
    tick(last, "12-07 09:15:02 KST"); tick(count, "1 / 1개"); await wait(600);
    tick(st, "메일 확인 대기"); await wait(2400);
  });

  demo("s-alert", async (ctx) => {
    const { root, wait, step } = ctx, msg = $(root, "[data-msg]"), btn = $(root, "[data-toggle]");
    show(msg, false); msg.classList.remove("open"); btn.textContent = "본문 보기 ▾"; hidePointer(ctx);
    step(0); await wait(400); show(msg); await wait(1600);
    step(1); await pointAt(ctx, btn); msg.classList.add("open"); btn.textContent = "접기 ▴"; await wait(2600);
    step(2); await pointAt(ctx, btn); msg.classList.remove("open"); btn.textContent = "본문 보기 ▾"; hidePointer(ctx); await wait(1600);
  });

  demo("s-reply", async (ctx) => {
    const { root, wait, step } = ctx, me = $(root, "[data-me]"), typed = $(root, "[data-typed]"), draft = $(root, "[data-draft]"),
      dText = $(root, "[data-draft-text]"), btns = $(root, "[data-btns]"), done = $(root, "[data-done]"), doneText = $(root, "[data-done-text]");
    [me, draft, done].forEach((el) => show(el, false)); typed.textContent = ""; btns.classList.remove("gone"); draft.classList.remove("open"); hidePointer(ctx);
    dText.textContent = "회신 초안을 만드는 중입니다…"; doneText.textContent = "회신 메일을 보내는 중입니다…";
    step(0); await wait(400); show(me);
    const text = "복제 서비스를 재시작했습니다. 30분 뒤에도 지연되면 알려 주세요.";
    for (let i = 1; i <= text.length; i++) { typed.textContent = text.slice(0, i); await wait(reduce ? 0 : 35); }
    await wait(500);
    step(1); show(draft); await wait(1300);
    dText.innerHTML = "메일 회신 초안<br>보내는 사람: support@example.com<br>받는 사람: case@cloudian.example<br>제목: Re: [01024587] Bucket replication lag";
    draft.classList.add("open"); await wait(2200);
    step(2); await pointAt(ctx, $(root, "[data-send]")); hidePointer(ctx); btns.classList.add("gone"); show(done); await wait(1200);
    step(3); doneText.innerHTML = "✅ 발송 확인<br>SMTP 서버가 회신 메일을 접수했습니다.<br>보낸 편지함에 사본을 저장했습니다."; await wait(2600);
  });

  demo("s-re", async (ctx) => {
    const { root, wait, step } = ctx, q = $(root, '[data-f="q"]'), rows = $$(root, ".uid-row"), res = $(root, "[data-result]"), toast = $(root, "[data-toast]");
    $(q, ".v").textContent = ""; rows.forEach((r) => r.classList.remove("dim", "hit")); show(res, false); show(toast, false); hidePointer(ctx);
    step(0); await wait(400); await pointAt(ctx, q, false); await type(ctx, q, "01024587");
    await pointAt(ctx, $(root, "[data-search]")); rows.forEach((r) => r.classList.toggle("dim", r.dataset.k !== "b")); await wait(900);
    step(1); await pointAt(ctx, $(root, "[data-re]")); hidePointer(ctx); $(root, '[data-k="b"]').classList.add("hit");
    step(2); show(res); await wait(1100); show(toast); await wait(2600);
  });
})();
