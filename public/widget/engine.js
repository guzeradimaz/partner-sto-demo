/* Partner STO: slot engine for the web widget and the bot emulator.
   A JS port of bot/partner_bot/schedule.py (same rules, one day, times in minutes from midnight).
   Data comes from ../data/config.json: posts with hours and services, service durations, slot step. */
(function (root) {
  'use strict';
  const hm = s => { const [h, m] = s.split(':').map(Number); return h * 60 + m; };
  const fmt = m => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
  const ACTIVE = b => b.status === 'booked' || b.status === 'in_work';
  const svc = (cfg, id) => cfg.services.find(s => s.id === id);
  const post = (cfg, id) => cfg.posts.find(p => p.id === id);
  // weekday: 0 = Monday, like Python date.weekday()
  const hours = (cfg, pid, weekday) => {
    const p = post(cfg, pid);
    if (weekday != null && (p.days_off || []).includes(weekday)) return null;
    return [hm(p.open), hm(p.close)];
  };
  const postsFor = (cfg, sid) => cfg.posts.filter(p => p.services.includes(sid)).map(p => p.id);

  function postIsFree(cfg, bs, pid, start, dur, weekday, ignore) {
    const h = hours(cfg, pid, weekday);
    if (!h || start < h[0] || start + dur > h[1]) return false;
    return !bs.some(b => b.id !== ignore && b.post === pid && ACTIVE(b) && start < b.start + b.dur && b.start < start + dur);
  }
  function pickPost(cfg, bs, sid, start, weekday, ignore) {
    const dur = svc(cfg, sid).duration;
    return postsFor(cfg, sid).find(pid => postIsFree(cfg, bs, pid, start, dur, weekday, ignore)) || null;
  }
  /* free start times: [{t, post}] ; nowMin = current minute (or -1 for a future day) */
  function freeSlots(cfg, bs, sid, weekday, nowMin) {
    const hs = postsFor(cfg, sid).map(pid => hours(cfg, pid, weekday)).filter(Boolean);
    if (!hs.length) return [];
    const from = Math.min(...hs.map(h => h[0])), to = Math.max(...hs.map(h => h[1]));
    const earliest = nowMin == null || nowMin < 0 ? -1 : nowMin + cfg.min_lead_min;
    const out = [];
    for (let t = from; t < to; t += cfg.slot_step_min) {
      if (t < earliest) continue;
      const p = pickPost(cfg, bs, sid, t, weekday);
      if (p) out.push({ t, post: p });
    }
    return out;
  }
  /* client is late: shift his booking, push or move the following ones; returns changes */
  function applyLate(cfg, bs, id, minutes, weekday) {
    const b = bs.find(x => x.id === id), since = b.start;
    const changes = [{ id, from: b.start, to: b.start + minutes, fromPost: b.post, toPost: b.post }];
    b.start += minutes;
    let prevEnd = b.start + b.dur;
    const followers = bs.filter(x => x.id !== id && x.post === b.post && x.status === 'booked' && x.start >= since)
      .sort((a, c) => a.start - c.start);
    for (const f of followers) {
      if (f.start >= prevEnd) break;
      const alt = postsFor(cfg, f.svc).find(pid => pid !== f.post && postIsFree(cfg, bs, pid, f.start, f.dur, weekday, f.id));
      if (alt) { changes.push({ id: f.id, from: f.start, to: f.start, fromPost: f.post, toPost: alt }); f.post = alt; continue; }
      changes.push({ id: f.id, from: f.start, to: prevEnd, fromPost: f.post, toPost: f.post });
      f.start = prevEnd; prevEnd = f.start + f.dur;
    }
    return changes;
  }
  /* post is free from `freeFrom`: offer the next client on it to come earlier */
  function earlyOffer(cfg, bs, pid, freeFrom, weekday) {
    const step = cfg.slot_step_min;
    freeFrom = Math.ceil(freeFrom / step) * step;
    const next = bs.filter(b => b.post === pid && b.status === 'booked' && b.start >= freeFrom).sort((a, c) => a.start - c.start)[0];
    if (!next) return null;
    const ends = bs.filter(b => b.post === pid && ACTIVE(b) && b.start + b.dur <= next.start && b.start + b.dur > freeFrom).map(b => b.start + b.dur);
    const gap = Math.max(freeFrom, ...ends);
    if (next.start - gap < cfg.early_notice_min) return null;
    if (!postIsFree(cfg, bs, pid, gap, next.dur, weekday, next.id)) return null;
    return { id: next.id, from: next.start, to: gap, post: pid };
  }
  function dayLoad(cfg, bs, weekday) {
    const out = {};
    cfg.posts.forEach(p => {
      const h = hours(cfg, p.id, weekday);
      const busy = bs.filter(b => b.post === p.id && ACTIVE(b)).reduce((s, b) => s + b.dur, 0);
      out[p.id] = h ? Math.round(100 * busy / (h[1] - h[0])) : 0;
    });
    return out;
  }
  /* demo bookings for "today" - same list as bot/partner_bot/seed.py (day 0) */
  const DEMO = [
    ['p1', 'chassis', '17:30', 'Сергей', 'Opel Astra 2011'],
    ['p1', 'to', '20:00', 'Игорь', 'Renault Logan 2016'],
    ['p2', 'diag', '18:00', 'Ольга', 'Kia Rio 2018'],
    ['p2', 'chassis', '19:00', 'Павел', 'Skoda Octavia 2014'],
    ['p3', 'body', '18:30', 'Наталья', 'Toyota Corolla 2010'],
    ['p3', 'body', '20:00', 'Виктор', 'Ford Focus 2013']
  ];
  function demoBookings(cfg) {
    return DEMO.map((d, i) => ({ id: i + 1, post: d[0], svc: d[1], start: hm(d[2]), dur: svc(cfg, d[1]).duration, status: 'booked', name: d[3], car: d[4] }));
  }
  /* review helper, template mode - a port of bot/partner_bot/reviews.py:template_replies (no invented facts) */
  const TOPICS = [
    ['wait', /жд|прожд|очеред|толп|балаган|опозд|час[ау]?(?![а-яё])|долго|19:00|время/, 'долгое ожидание и неразбериху с очередью'],
    ['price', /дорог|цен|переплат|счёт|счет|навязал/, 'вопрос с ценой'],
    ['quality', /не почини|сломал|опять|снова|плохо сделал|некачеств|брак/, 'результат ремонта'],
    ['rude', /хам|груб|нахам|не отвеча|игнор/, 'общение с нами']
  ];
  function detectTopic(text) {
    const t = text.toLowerCase();
    for (const [k, re, phrase] of TOPICS) if (re.test(t)) return [k, phrase];
    return ['other', 'неудачный визит'];
  }
  function reviewTemplates(text, cfg) {
    const phone = cfg.business.phone, t = text.toLowerCase();
    if (/спасиб|рекоменд|отличн|быстро сделал|всё супер|все супер|молодц/.test(t) && !/не рекоменд|ужас|уехал|никогда/.test(t))
      return ['Спасибо за отзыв! Рады, что всё получилось. Будем ждать вас снова.',
        'Спасибо, что нашли время написать! Нам важно, что вы довольны. Если что-то понадобится, звоните: ' + phone + '.'];
    const [key, phrase] = detectTopic(text);
    if (key === 'wait') return [
      'Простите за ожидание и неразбериху у сервиса - так быть не должно. Позвоните нам, пожалуйста, по номеру ' + phone + ', разберёмся и подберём удобное время.',
      'Нам очень жаль, что вы потратили время и уехали без ремонта. Спасибо, что написали об этом прямо. Будем рады, если дадите нам ещё шанс: позвоните по номеру ' + phone + ', а если удобно, можно записаться онлайн на конкретное время.'];
    const upset = {price: 'вопрос с ценой вас расстроил', quality: 'результат ремонта вас расстроил', rude: 'общение с нами вас расстроило'}[key] || 'визит к нам вас расстроил';
    return ['Извините за ' + phrase + '. Позвоните нам, пожалуйста, по номеру ' + phone + ' - хотим разобраться в ситуации.',
      'Спасибо, что написали. Нам жаль, что ' + upset + '. Расскажите подробности по телефону ' + phone + ', постараемся всё решить. Если удобно, можно записаться онлайн на точное время.'];
  }
  root.PartnerEngine = { hm, fmt, svc, post, postsFor, postIsFree, pickPost, freeSlots, applyLate, earlyOffer, dayLoad, demoBookings, detectTopic, reviewTemplates };
  if (typeof module !== 'undefined') module.exports = root.PartnerEngine;
})(typeof window !== 'undefined' ? window : globalThis);
