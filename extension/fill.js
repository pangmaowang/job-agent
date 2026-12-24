// Serialized by chrome.scripting into the active tab's isolated world, so it must stand alone.
// It only writes what the user prepared, leaves everything else to the user, and never submits.
// With learn it only reads: true returns what the user typed that may be reused on other applications,
// "open" returns the questions that need a written answer.
async function fillForm(pack, learn = false) {
  const { hostname, pathname, protocol, port } = location;
  const greenhouse =
    /^(?:job-boards|boards)\.greenhouse\.io$/.test(hostname) && /^\/[\w-]+\/jobs\/\d+\/?$/.test(pathname);
  const ashby =
    hostname === "jobs.ashbyhq.com" && /^\/\w(?:[\w.-]|%20)*\/[a-z0-9-]+(?:\/application)?\/?$/i.test(pathname);
  if (protocol !== "https:" || port || !(greenhouse || ashby))
    return { problem: "仅支持 Greenhouse 与 Ashby 的职位申请页。" };
  if (document.querySelector("input[type=password]")) return { problem: "页面包含登录表单，请手动处理。" };
  const start = location.href;
  const wait = (ms) => new Promise((done) => setTimeout(done, ms));
  const { contact = {}, answers = {}, more = [], own = [], resume, letter } = pack;

  // Whatever the page does while we type, nothing may be sent off as an application.
  const block = (event) => {
    event.preventDefault();
    event.stopImmediatePropagation();
  };
  if (!learn) window.addEventListener("submit", block, true);

  const tidy = (s) => (s || "").replace(/\s+/g, " ").trim();
  const plain = (s) =>
    tidy(
      (s || "")
        .toLowerCase()
        .replace(/[_-]+/g, " ")
        .replace(/[*:：]/g, "")
        .replace(/\((?:optional|required)\)/g, ""),
    );
  const CONTACT = {
    "first name": "firstName",
    "given name": "firstName",
    "last name": "lastName",
    "family name": "lastName",
    "full name": "fullName",
    name: "fullName",
    "first and last name": "fullName",
    "first and last name (preferred name)": "fullName",
    email: "email",
    "email address": "email",
    "e mail": "email",
    phone: "phone",
    "phone number": "phone",
    "what is your phone number": "phone",
    "what is your phone number?": "phone",
    "mobile phone": "phone",
    linkedin: "linkedin",
    "linkedin profile": "linkedin",
    "linkedin url": "linkedin",
    "linkedin profile url": "linkedin",
    github: "github",
    "github url": "github",
    "github profile": "github",
    website: "portfolio",
    "personal website": "portfolio",
    portfolio: "portfolio",
    "portfolio url": "portfolio",
    "website or portfolio": "portfolio",
    "systemfield name": "fullName",
    "systemfield email": "email",
  };
  // Matters only the user may state. Checked before any saved answer.
  const PERSONAL =
    /\b(?:gender|sex|sexual|pronouns?|race|racial|ethnic\w*|hispanic|latin[oax]|veteran|military|armed forces|disab\w*|lgbt\w*|transgender|religio\w*|nationality|date of birth|birthday|age|marital|pregnan\w*|criminal|convict\w*|felony|consent|agree|acknowledge|certify|attest|signature|captcha|password|social security|ssn|passport|bribery|relationships?)\b/i;
  const ABROAD =
    /\b(?:UK|United Kingdom|Britain|England|Canada|Ireland|Germany|France|Spain|Poland|Netherlands|Sweden|Europe(?:an)?|EU|EEA|India|Singapore|Australia|Japan|Israel|Mexico|Brazil|Iran|Cuba|Syria|North Korea|Russia|China|Portugal|Italy|Switzerland|Denmark|Norway|Finland|Austria|Belgium|London|Berlin|Munich|Dublin|Paris|Toronto|Amsterdam)\b/;
  const HOME = /\b(?:US|USA|United States|America)\b|U\.S\./;

  const STATES = Object.fromEntries(
    "Alabama AL,Alaska AK,Arizona AZ,Arkansas AR,California CA,Colorado CO,Connecticut CT,Delaware DE,District of Columbia DC,Florida FL,Georgia GA,Hawaii HI,Idaho ID,Illinois IL,Indiana IN,Iowa IA,Kansas KS,Kentucky KY,Louisiana LA,Maine ME,Maryland MD,Massachusetts MA,Michigan MI,Minnesota MN,Mississippi MS,Missouri MO,Montana MT,Nebraska NE,Nevada NV,New Hampshire NH,New Jersey NJ,New Mexico NM,New York NY,North Carolina NC,North Dakota ND,Ohio OH,Oklahoma OK,Oregon OR,Pennsylvania PA,Rhode Island RI,South Carolina SC,South Dakota SD,Tennessee TN,Texas TX,Utah UT,Vermont VT,Virginia VA,Washington WA,West Virginia WV,Wisconsin WI,Wyoming WY"
      .split(",")
      .map((s) => [s.slice(0, -3).toLowerCase(), s.slice(-2)]),
  );

  /** Where the job is: "us", "abroad" (also when only some of it is), or "" when the page does not say. */
  const place = (() => {
    const found = [];
    const walk = (x) => {
      if (Array.isArray(x)) x.forEach(walk);
      else if (x && typeof x === "object") {
        const land = x.address?.addressCountry || (x["@type"] === "Country" ? x : null);
        if (land) found.push(String(land.name || land));
      }
    };
    for (const node of document.querySelectorAll('script[type="application/ld+json"]'))
      try {
        const job = JSON.parse(node.textContent);
        if (job["@type"] === "JobPosting") walk([job.jobLocation, job.applicantLocationRequirements]);
      } catch {}
    const isUS = /^(?:US|USA|U\.S\.(?:A\.)?|United States(?: of America)?)$/i;
    if (found.length) return found.every((x) => isUS.test(x.trim())) ? "us" : "abroad";
    const text = tidy(document.querySelector(".job__location")?.innerText);
    if (ABROAD.test(text)) return "abroad";
    const states =
      /,\s*(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])\b/;
    return HOME.test(text) || states.test(text) ? "us" : "";
  })();

  /** The saved answer key for a question, or null when it is not clearly one of them. */
  function topic(q) {
    if (q.length > 420 || /\b[ab]\)/.test(q) || ABROAD.test(q)) return null;
    // Questions that ask for more than the saved answer says.
    if (/verif|proof|\bprovide\b.*\bdocument|on-?call|travel|weekend|overtime|\bshifts?\b|\binterviews?\b/i.test(q))
      return null;
    const sponsor = /sponsor/i.test(q);
    const us = HOME.test(q);
    if (/citizen/i.test(q))
      return /(?:\b(?:US|USA|United States|American)|U\.S\.)\s+citizen|citizens?\b.{0,40}(?:\b(?:US|USA|United States)\b|U\.S\.)/i.test(
        q,
      ) &&
        !/export|control/i.test(q) &&
        /permanent resident|green card/i.test(q) &&
        !sponsor &&
        !/authori[sz]ed|refugee|asyl/i.test(q)
        ? "citizen"
        : null;
    // "authorized to work without sponsorship" asks two things at once.
    const allowed = /(?:authori[sz]ed|eligible|permitted|right|authori[sz]ation).{0,30}\bwork\b/i.test(q);
    // Saved answers are about the US, so the question or the job has to be too.
    if ((sponsor || allowed) && !us && (place !== "us" || /country (?:(?:where|in which|that|which) )?you\b/i.test(q)))
      return null;
    if (sponsor)
      return /\b(?:require|need)\b[^?]*\b(?:sponsor|visa)/i.test(q) &&
        !/\bare you (?:\w+ ){0,2}(?:authori[sz]ed|eligible)\b/i.test(q) &&
        !/without|not require|not need/i.test(q)
        ? "sponsorship"
        : null;
    // "for any employer" can be a no for someone who needs a sponsor.
    if (allowed)
      return /without/i.test(q) || (/any employer/i.test(q) && answers.sponsorship !== "no") ? null : "authorized";
    if (
      place === "abroad" &&
      !us &&
      /relocat|office|on-?site|in[- ]person|hybrid|commut|salary|compensation|\bpay\b/i.test(q)
    )
      return null;
    const willing = /\b(?:willing|able|open|comfortable|commit)\b/i.test(q);
    const move = /relocat/i.test(q);
    const office = /\boffices?\b|on-?site|in[- ]person|hybrid|commut/i.test(q);
    if (willing && move && office) return answers.onsite === answers.relocate ? "onsite" : null;
    if (willing && move) return "relocate";
    if (willing && office) return "onsite";
    if (/^(?:current )?country(?: of residen\w+)?$/i.test(plain(q))) return "country";
    if (/\bstate\b.{0,25}\b(?:residen\w+|live|located)\b|\bcurrent state\b|^state$/i.test(plain(q))) return "state";
    if (
      /^(?:(?:please enter )?your )?(?:current )?(?:working )?(?:location|city|location \(city\))$|^(?:where|what city) (?:do you currently (?:reside|live)|are you (?:currently )?(?:located|based))(?: in)?\??$/i.test(
        plain(q),
      )
    )
      return "city";
    // Only the whole question, not "how did you find out what broke" or "... and why did you apply".
    if (
      /^(?:how|where) did you (?:first )?(?:hear|find out|find|learn|discover)\b/i.test(q) &&
      q.length < 160 &&
      !/\band (?:what|why|how)\b/i.test(q)
    )
      return "source";
    // One saved figure cannot be both ends of a range.
    if (
      /\b(?:beginning|end|minimum|maximum|lowest|highest|low|high|current)\b/i.test(q) &&
      /salary|compensation|\bpay\b/i.test(q)
    )
      return null;
    if (
      /(?:desired|expected|target|expectations?).{0,30}(?:salary|compensation|pay)\b|(?:salary|compensation|pay)\b.{0,20}(?:expectation|requirement|range)/i.test(
        q,
      )
    )
      return "salary";
    if (/(?:earliest|when|available).{0,40}\b(?:start|join)\b|\bstart date\b(?! (?:month|year))/i.test(q))
      return "start";
    return null;
  }
  /** "Link to your Github profile" and the like. Anything that offers a choice of links is left alone. */
  function link(q) {
    const word = plain(q)
      .replace(/\(if applicable\)|[?.,]/g, "")
      .replace(/\b(?:please|add|share|provide|enter|link|to|a|your|the|personal|profile|url|page)\b/g, "")
      .replace(/\s+/g, " ")
      .trim();
    return {
      linkedin: "linkedin",
      github: "github",
      website: "portfolio",
      portfolio: "portfolio",
      "website/portfolio": "portfolio",
    }[word];
  }
  /** Facts with one fixed answer: legal and preferred names, current job, school. The whole question has to match. */
  function fact(q) {
    const w = tidy(
      plain(q)
        .replace(/\(if applicable\)/g, "")
        .replace(/[()?.,]/g, " ")
        .replace(/&/g, "and")
        .replace(/\s*\/\s*/g, " or "),
    )
      .replace(/^(?:(?:what|who) is|please (?:provide|enter)|enter) /, "")
      .replace(/^the name of /, "")
      .replace(/^your /, "");
    const two = (a, b) => (a && b ? `${a} ${b}` : "");
    if (/^preferred (?:first )?name$/.test(w)) return { key: "preferred", value: answers.preferred };
    if (/^preferred (?:first and last|full) name$/.test(w)) return { value: two(answers.preferred, contact.lastName) };
    if (/^legal (?:first|given) name$/.test(w)) return { key: "legalFirst", value: answers.legalFirst };
    if (/^legal (?:last|family) name$/.test(w)) return { key: "legalLast", value: answers.legalLast };
    if (/^(?:legal first and last name|first and last legal name|first and last name legal name)$/.test(w))
      return { value: two(answers.legalFirst, answers.legalLast) };
    if (
      /^(?:legal name|full legal name|legal full name|full name (?:exactly )?as it appears on your government issued (?:id|identification))$/.test(
        w,
      )
    )
      return { key: "legalFull", value: answers.legalFull };
    const now = "(?:current|most recent)(?: or (?:current|most recent|previous|last))?";
    if (RegExp(`^${now} (?:company|employer)(?: name)?$`).test(w)) return { key: "employer", value: answers.employer };
    if (RegExp(`^${now} (?:job title|role title|title)$`).test(w)) return { key: "title", value: answers.title };
    if (/^(?:school|school name|university)$/.test(w)) return { key: "school", value: answers.school };
    if (w === "degree") return { key: "degree", value: answers.degree };
    if (/^(?:discipline|major|field of study)$/.test(w)) return { key: "discipline", value: answers.discipline };
    if (
      /^(?:what|which) country (?:do you (?:currently )?(?:live|reside)|are you (?:currently )?(?:based|located))(?: in)?$/.test(
        w,
      )
    )
      return { key: "country", value: answers.country };
    // "Do you live in the US or Canada?" follows from living in the US; a no is left to the user.
    const land = "(?:the )?(?:United States(?: of America)?|USA?|U\\.S\\.(?:A\\.)?|Canada|Mexico)";
    if (
      HOME.test(q) &&
      RegExp(
        `^(?:are you (?:currently )?(?:located|based|residing|living)|do you (?:currently )?(?:live|reside)) in ${land}(?:(?:,| or|, or) ${land})*\\s*\\?[\\s*]*(?:Please note[^?]*)?$`,
        "i",
      ).test(q)
    )
      return { value: /^(?:us|usa|united states(?: of america)?)$/.test(plain(answers.country)) ? "Yes" : "" };
    return null;
  }
  const saved = new Map(more.map(([q, a]) => [plain(q), a]));
  const written = new Map(own.map(([q, a]) => [plain(q), a])); // confirmed for this job only
  const SAY = { yes: "Yes", no: "No" };

  /** {value, key} to enter for a question, or {why} for the user. */
  function answer(q, el) {
    const word = plain(q);
    if (written.has(word)) return { value: written.get(word) };
    if (saved.has(word)) return { value: saved.get(word) };
    if (PERSONAL.test(q)) return { why: "涉及个人信息或声明，由你决定" };
    const known = CONTACT[word] || link(q);
    if (known) {
      // The page's own hints must not say something else, such as name="salary".
      const hints = [el.name, el.id, el.placeholder].map((s) => CONTACT[plain(s)]).filter(Boolean);
      if (el.type === "email") hints.push("email");
      if (el.type === "tel") hints.push("phone");
      const odd = /salary|visa|legal|sponsor|gender|race/i.test(
        [el.name, el.id, el.placeholder, el.autocomplete].join(" "),
      );
      if (odd || hints.some((k) => k !== known)) return { why: "页面标注不一致，请核对" };
      return contact[known] ? { value: contact[known] } : { why: "你还没有填这项资料" };
    }
    const own = fact(q);
    if (own) return own.value ? { value: own.value } : { why: "你还没有准备这个答案" };
    const key = topic(q);
    if (!key && place !== "us" && /sponsor|visa|authori[sz]|relocat|salary/i.test(q))
      return { why: place ? "岗位不只在美国，准备的答案可能不适用" : "没说是不是问美国，请自己确认" };
    if (!key) return { why: "没有准备过这个问题的答案" };
    if (!answers[key]) return { why: "你还没有准备这个答案" };
    const value = SAY[answers[key]] || answers[key];
    return { value, also: key === "state" ? STATES[plain(value)] : undefined };
  }

  /** The one option that says exactly this, allowing "Yes, I do" for "Yes". */
  function choose(options, value) {
    const bare = (s) => plain(s).replace(/ city(?=,)/, ""); // "New York City, New York"
    const want = bare(value);
    const same = options.filter((o) => bare(o.text) === want);
    if (same.length) return same.length === 1 ? same[0] : null;
    const near = options.filter(
      (o) => bare(o.text).startsWith(want) && !/^\s*[\p{L}\p{N}]/u.test(bare(o.text).slice(want.length)),
    );
    return near.length === 1 ? near[0] : null;
  }
  /** The only place that clicks. Anything that could send the form is refused. */
  function press(el) {
    const button = el.closest("button,input");
    if (button && ["submit", "image", "reset"].includes(button.type) && button.type !== "radio") return false;
    if (/\b(?:submit|apply)\b/i.test(tidy(el.textContent))) return false;
    el.click();
    return true;
  }
  function type(el, value) {
    const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, value);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }
  /** The field holds what was entered; sites may add dashes or a country code to a phone number. */
  const holds = (el, value) => {
    const digits = (s) => s.replace(/\D/g, "").slice(-10);
    if (el.type === "tel") return digits(value).length > 6 && digits(el.value) === digits(value);
    return tidy(el.value).slice(0, 200) === tidy(value).slice(0, 200);
  };
  const seen = (el) => {
    const box = el.getBoundingClientRect();
    return (
      el.isConnected &&
      !el.closest("[hidden],[inert],[aria-hidden=true]") &&
      el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) &&
      box.width > 1 &&
      box.height > 1
    );
  };
  const entry = (el) => el.closest("[data-field-path],fieldset,[role=radiogroup]");
  function question(el, group) {
    const own = group ? [] : [...(el.labels || [])].map((l) => l.innerText);
    const ids = (el.getAttribute("aria-labelledby") || "")
      .split(/\s+/)
      .map((id) => document.getElementById(id)?.innerText);
    const outer = entry(el)?.querySelector(".ashby-application-form-question-title,legend,label")?.innerText;
    return tidy(
      [
        ...own,
        ...ids,
        group ? null : el.getAttribute("aria-label"),
        outer,
        group ? null : el.placeholder || el.name,
      ].filter(Boolean)[0],
    );
  }
  const needed = (el, q) =>
    el.required ||
    el.getAttribute("aria-required") === "true" ||
    /\*\s*$/.test(q) ||
    /required/i.test(entry(el)?.querySelector(".ashby-application-form-question-title")?.className || "");

  const done = new Map(); // control -> {q, state, a, required, box}
  const note = (el, q, state, a, required, box = el) =>
    done.set(el, { q: q.slice(0, 160), state, a: String(a).slice(0, 200), required, box });

  async function dropdown(el, value, also, again = true) {
    const control = el.closest(".select__control") || el;
    const root = el.closest(".select-shell") || entry(el) || el.parentElement;
    const options = () => {
      const listed = document.getElementById(el.getAttribute("aria-controls") || el.getAttribute("aria-owns") || "");
      return [...(listed || root).querySelectorAll("[role=option]")].map((node) => ({
        node,
        text: tidy(node.innerText),
      }));
    };
    const react = el.classList.contains("select__input");
    el.focus();
    if (react)
      // Greenhouse opens the menu on release, not on press.
      for (const kind of ["mousedown", "mouseup"])
        control.dispatchEvent(new MouseEvent(kind, { bubbles: true, cancelable: true, button: 0 }));
    else type(el, value);
    let pick = null,
      loaded = false;
    for (let i = 0; i < 35 && !pick; i++) {
      // Long lists such as cities load only once something is typed.
      if (react && i === 4) type(el, value);
      await wait(100);
      pick = choose(options(), value) || (also ? choose(options(), also) : null);
      loaded ||= options().length > 0;
      if (!pick && i > 18 && loaded) break; // loaded, but nothing says this
    }
    if (pick) {
      pick.node.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }));
      press(pick.node);
      await wait(150);
    } else type(el, "");
    el.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    el.blur();
    if (!pick && !loaded && again) {
      // A slow lookup: one more try.
      await wait(300);
      return dropdown(el, value, also, false);
    }
    const shown = tidy(root.querySelector(".select__single-value")?.innerText || el.value);
    // The phone country list shows only "+1" for "United States +1".
    const same = plain(shown) === plain(pick?.text) || (/^\+\d+$/.test(shown) && pick?.text.endsWith(" " + shown));
    return pick && same ? pick.text : null;
  }

  async function scan() {
    for (const group of document.querySelectorAll("[role=group]")) {
      const buttons = [...group.querySelectorAll("button[data-option]")];
      if (!buttons.length || done.has(group) || !seen(group)) continue;
      const q = question(group, true),
        must = needed(group, q);
      const now = buttons.find((b) => b.getAttribute("aria-pressed") === "true");
      if (now) {
        note(group, q, "kept", now.innerText, must);
        continue;
      }
      const { value, why } = answer(q, group);
      const pick =
        value &&
        choose(
          buttons.map((node) => ({ node, text: tidy(node.innerText) })),
          value,
        );
      if (pick && press(pick.node)) await wait(80);
      if (pick?.node.getAttribute("aria-pressed") === "true") note(group, q, "filled", pick.text, must);
      else note(group, q, "todo", why || "没有对得上的选项", must);
    }
    const radios = new Map();
    for (const r of document.querySelectorAll("input[type=radio]"))
      if (r.name) radios.set(r.name, [...(radios.get(r.name) || []), r]);
    for (const set of radios.values()) {
      const [head] = set,
        box = entry(head) || head;
      if (done.has(head)) continue;
      const q = question(head, true),
        must = set.some((r) => needed(r, q));
      const text = (r) => tidy(r.labels?.[0]?.innerText || r.value);
      const now = set.find((r) => r.checked);
      if (now) {
        note(head, q, "kept", text(now), must, box);
        continue;
      }
      const { value, why } = q ? answer(q, head) : { why: "看不出问的是什么" };
      const pick =
        value &&
        choose(
          set.map((node) => ({ node, text: text(node) })),
          value,
        );
      if (pick) {
        pick.node.click();
        await wait(80);
      }
      if (pick?.node.checked) note(head, q, "filled", pick.text, must, box);
      else note(head, q, "todo", why || "没有对得上的选项", must, box);
    }
    for (const el of document.querySelectorAll("input,select,textarea")) {
      if (location.href !== start) return;
      if (done.has(el) || ["hidden", "file", "radio", "submit", "button", "image", "reset", "search"].includes(el.type))
        continue;
      if (
        el.closest(".iti__dropdown-content,.iti__country-container,.grecaptcha-badge") ||
        el.matches("[tabindex='-1']")
      )
        continue;
      const combo = el.getAttribute("role") === "combobox";
      const shell = combo ? el.closest(".select__control,[data-field-path]") || el : el;
      if (!seen(shell)) continue;
      const q = question(el);
      if (el.type === "checkbox") {
        const must = needed(el, q);
        note(el, q, el.checked ? "kept" : "todo", el.checked ? "已勾选" : "勾选项由你决定", must);
        continue;
      }
      const must = needed(el, q);
      const now = combo
        ? tidy(shell.querySelector(".select__single-value,.select__multi-value")?.innerText) || el.value
        : el.value;
      if (now || el.matches(":disabled,[readonly]")) {
        note(el, q, "kept", now || "不可编辑", must, shell);
        continue;
      }
      const { value, also, why } = answer(q, el);
      if (!value) {
        note(el, q, "todo", why, must, shell);
        continue;
      }
      if (combo) {
        const got = await dropdown(el, value, also);
        note(el, q, got ? "filled" : "todo", got || `没有选到「${value}」，请手动选择`, must, shell);
      } else if (el instanceof HTMLSelectElement) {
        const list = [...el.options].map((node) => ({ node, text: node.text }));
        const pick = choose(list, value) || (also ? choose(list, also) : null);
        if (pick) {
          el.value = pick.node.value;
          el.dispatchEvent(new Event("change", { bubbles: true }));
        }
        note(el, q, pick ? "filled" : "todo", pick ? pick.text : "没有对得上的选项", must);
      } else if (el.maxLength >= 0 && value.length > el.maxLength) {
        note(el, q, "todo", "准备的内容太长", must);
      } else {
        type(el, value);
        const ok = holds(el, value);
        note(el, q, ok ? "filled" : "todo", ok ? value : "网站没有接受，请手动填写", must);
      }
    }
  }

  function attach(selector, name, file) {
    const el = document.querySelector(selector);
    if (!el || done.has(el)) return;
    const box = el.closest("[data-field-path],.file-upload") || el.parentElement;
    if (el.files.length || /\.(?:pdf|docx?|txt|rtf)\b/i.test(box.innerText))
      return note(el, name, "kept", "已有附件", true, box);
    if (!file)
      return note(el, name, "todo", "请自己上传", needed(el, "") || box.getAttribute("aria-required") === "true", box);
    const bag = new DataTransfer();
    bag.items.add(file);
    el.files = bag.files;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    note(el, name, "filled", file.name, true, box);
  }

  // Never kept: personal or legal matters, and anything about work permits beyond the prepared answers.
  const NEVER =
    /sponsor|visa|authori[sz]|eligib|citizen|immigra|\blegal|clearance|export|\bable to work in\b|\bidentify\b|health|medical|mental|accommodat|consent|confidential|acknowledg|agreement|privacy|fugitive|justice|unlawful|illegal|\balien\b|narcotic|\bdrugs?\b|substance|renounc|\bcharged\b|\bcrimes?\b|arrest|\bknow anyone\b|\brefer(?:red|ral|rer)|\brelat(?:ed|ive)|famil(?:y|ies)|emergency|\bdate\b|\bsign(?:ed|ature)?\b/i;
  // The right answer may differ at the next company, so it is not kept either.
  const VARIES =
    /\b(?:this|here|us|our|ours|we|role|position|job|company|team|above|below|following|selected|locat\w*|based|resid\w*|live|relocat\w*|offices?|commut\w*|on-?site|in[- ]person|hybrid|salary|compensation|pay|when|availab\w*|start|notice|interviews?|why|if|it|interest\w*|excit\w*|apply|compel\w*|join|opportunity|intend|remote\w*|work(?:ing)? from|specify|additional|anything else|cover letter|submission|(?:next|last|past) (?:\d+ )?(?:days?|weeks?|months?|years?))\b|^other$/i;
  const LEARN = [
    "authorized",
    "sponsorship",
    "citizen",
    "country",
    "state",
    "city",
    "source",
    "preferred",
    "legalFirst",
    "legalLast",
    "legalFull",
    "employer",
    "title",
    "school",
    "degree",
    "discipline",
  ];

  /** What the page holds now that Job Agent does not know yet. Reads only. */
  function collect() {
    const found = new Map(),
      skipped = new Map(),
      clash = new Set();
    const take = (raw, now, el) => {
      const q = tidy(raw).replace(/[\s*]+$/, ""),
        text = (now || "").trim(),
        a = tidy(text),
        word = plain(q);
      if (!q || !a) return;
      const skip = (why) => skipped.set(word, { q, why });
      const offer = (more) => {
        const row = { q, a, sure: a.length <= 80, ...more },
          id = row.key || word,
          old = found.get(id);
        if (old && old.a !== row.a && /^(?:yes|no)$/i.test(row.a)) {
          found.delete(id);
          clash.add(id);
        }
        if (clash.has(id)) return skip("这一页上有两个不同的答案");
        if (!old) found.set(id, row); // one row per fact, the first on the page
      };
      if (written.has(word)) return; // written for this company, never for the next
      if (saved.has(word) && tidy(saved.get(word)) === a) return;
      if (PERSONAL.test(q)) return skip("个人信息或声明");
      if (CONTACT[word] || link(q) || ["email", "tel"].includes(el.type)) return;
      if (!saved.has(word)) {
        const own = fact(q),
          key = own ? own.key : topic(q);
        if (own && !key) return;
        if (key) {
          if (answers[key]) return;
          if (!LEARN.includes(key)) return skip("换个岗位可能不同，请在「申请资料」里填");
          if (/^(?:authorized|sponsorship|citizen)$/.test(key)) {
            const said = a.match(/^(yes|no)(?:[.,]? I (?:am|do|will|have|am not|do not|don't|will not|won't))?[.!]?$/i);
            return said ? offer({ key, a: said[1].toLowerCase() }) : skip("答案带条件，请在「申请资料」里填");
          }
          if (/^(?:country|state)$/.test(key) && /\d/.test(a)) return; // a phone code such as "+1"
          if (key === "city" && !/^[\p{L} .'’-]+,[\p{L} .,'’-]+$/u.test(a))
            return skip("看不出是哪个城市，请在「申请资料」里填");
          if (a.length > 200) return skip("内容太长");
          const long = key === "state" && Object.keys(STATES).find((x) => STATES[x] === a.toUpperCase());
          return offer({ key, a: long ? long.replace(/\b(?!of\b)\w/g, (x) => x.toUpperCase()) : a });
        }
      }
      if (NEVER.test(q) || ABROAD.test(q)) return skip("个人信息或声明");
      if (VARIES.test(q.replace(HOME, "").trim())) return skip("换一家公司，答案可能不同");
      if (q.length > 400 || a.length > 2000 || q.includes("=>") || /\n/.test(text)) return skip("内容太长或分了段");
      offer({});
    };
    for (const group of document.querySelectorAll("[role=group]"))
      if (seen(group))
        take(question(group, true), group.querySelector("button[data-option][aria-pressed=true]")?.innerText, group);
    for (const el of document.querySelectorAll("input,select,textarea")) {
      if (["hidden", "file", "checkbox", "submit", "button", "image", "reset", "search", "password"].includes(el.type))
        continue;
      if (
        el.closest(".iti__dropdown-content,.iti__country-container,.grecaptcha-badge") ||
        el.matches("[tabindex='-1']")
      )
        continue;
      if (el.type === "radio") {
        if (el.checked) take(question(el, true), el.labels?.[0]?.innerText || el.value, el);
        continue;
      }
      const combo = el.getAttribute("role") === "combobox";
      const shell = combo ? el.closest(".select__control,[data-field-path]") || el : el;
      if (!seen(shell) || shell.querySelector?.(".select__multi-value")) continue;
      take(
        question(el),
        combo
          ? shell.querySelector(".select__single-value")?.innerText || el.value
          : el instanceof HTMLSelectElement
            ? el.value && el.selectedOptions[0]?.text
            : el.value,
        el,
      );
    }
    return { learn: [...found.values()], skipped: [...skipped.values()] };
  }

  /** Questions that need a written answer, and the lines on the page about AI. Reads only. */
  function gather() {
    const open = new Map();
    const asks =
      /^(?:why|what|how|which|describe|tell|share|explain|give|walk|please (?:describe|tell|share|explain))\b/i;
    for (const el of document.querySelectorAll("textarea,input[type=text],input:not([type])")) {
      if (
        !seen(el) ||
        el.matches("[tabindex='-1'],[role=combobox],:disabled,[readonly]") ||
        el.closest(".grecaptcha-badge")
      )
        continue;
      const q = tidy(question(el)).replace(/[\s*]+$/, ""),
        word = plain(q),
        big = el instanceof HTMLTextAreaElement;
      if (!q || q.length > 1000 || (!big && (q.length < 25 || !asks.test(q)))) continue;
      if (written.has(word) || saved.has(word) || CONTACT[word] || link(q) || fact(q) || topic(q) || PERSONAL.test(q))
        continue;
      open.set(word, { q, max: Math.max(el.maxLength, 0), sure: big && (asks.test(q) || q.includes("?")) });
    }
    // Job Agent decides what these mean; here they are only collected.
    const ai = document.body.innerText
      .split(/\n|(?<=[.?!])\s/)
      .map(tidy)
      .filter((x) => x.length < 500 && /\bAI\b|artificial intelligence|ChatGPT|\bLLMs?\b|language model/i.test(x))
      .slice(0, 60);
    return { open: [...open.values()], ai };
  }
  if (learn) return learn === "open" ? gather() : collect();

  try {
    // A short, bounded window for fields that appear after others are answered.
    for (let i = 0; i < 3; i++) {
      await scan();
      await wait(250);
    }
    if (location.href === start) {
      const bytes = resume && Uint8Array.from(atob(resume.data), (c) => c.charCodeAt(0));
      attach(
        "input[type=file]#resume,input[type=file]#_systemfield_resume",
        "简历",
        bytes && new File([bytes], resume.name, { type: "application/pdf" }),
      );
      if (letter)
        attach(
          "input[type=file]#cover_letter",
          "求职信",
          new File([letter], "cover-letter.txt", { type: "text/plain" }),
        );
      await wait(600);
    }
  } finally {
    window.removeEventListener("submit", block, true);
  }
  const out = { filled: [], kept: [], todo: [] };
  for (const [el, r] of done) {
    // React may have put an old value back.
    if (
      r.state === "filled" &&
      el.matches("input:not([type=radio],[type=file],[role=combobox]),textarea") &&
      !holds(el, r.a)
    )
      Object.assign(r, { state: "todo", a: "网站改动了内容，请核对" });
    if (r.state === "todo") {
      r.box.style.outline = "3px solid #ffd84a";
      r.box.style.outlineOffset = "4px";
    } else r.box.style.outline = "";
    out[r.state].push({ q: r.q + (r.required && r.state === "todo" && !/\*$/.test(r.q) ? " *" : ""), a: r.a });
  }
  return out;
}
