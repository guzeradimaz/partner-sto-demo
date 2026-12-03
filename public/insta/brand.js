/* Brand data for the direct-automation emulator (insta/index.html).
   СТО «Partner», Минск, Купревича 12/1 (Уручье). Handle is a placeholder (условный): the real account is unknown.
   Services and prices mirror ../data/config.json; all prices are approximate demo values. */
window.BRAND = {
  name: 'Partner',
  handle: 'partner.sto.minsk',   // условный ник, реальный аккаунт не найден
  handleNote: 'условный ник',
  initials: 'P',
  category: 'СТО · диагностика, ходовая, кузов',
  city: 'Уручье',
  address: 'Минск, ул. Академика Купревича 12/1 (Уручье)',
  phone: '+375 29 575-05-90',
  phoneTel: '+375295750590',
  rating: '★ 4,2 · 84 отзыва в Google',
  // exact hours are unknown: open:0/close:24 keeps the emulator out of "night" mode
  hours: { text: 'и вечером, точные часы уточняются', open: 0, close: 24 },
  masters: ['мастер-приёмщик'],
  masterOnDuty: 'мастер-приёмщик',
  currency: 'BYN',
  priceNote: 'Цены примерные, без запчастей. Точно - после осмотра.',

  links: {
    booking: '../site/#book',
    bot: '../bot/',
    back: '../'
  },

  classes: [
    { t: 'Легковая', short: 'Легковая', keys: ['легков', 'седан', 'хэтчбек', 'хетчбек', 'универсал', 'passat', 'golf', 'astra', 'logan'] },
    { t: 'Кроссовер / внедорожник', short: 'Кроссовер', keys: ['кроссовер', 'внедорож', 'джип', 'suv', 'tiguan', 'rav4', 'x-trail'] }
  ],

  services: [
    { id: 'diag', name: 'Компьютерная диагностика', short: 'Диагностика', keys: ['диагност', 'чек', 'check', 'ошибк', 'горит'], p: [40, 50], dur: '~1 час' },
    { id: 'chassis', name: 'Ходовая: диагностика и ремонт', short: 'Ходовая', keys: ['ходов', 'подвеск', 'стучит', 'стук', 'амортиз', 'рычаг', 'стойк'], p: [50, 60], dur: '~1,5 часа' },
    { id: 'to', name: 'ТО: масло и фильтры', short: 'ТО', keys: ['то ', 'масл', 'фильтр', 'техобслуж'], p: [60, 70], dur: '~1 час' },
    { id: 'body', name: 'Кузовной ремонт', short: 'Кузов', keys: ['кузов', 'вмятин', 'покрас', 'царап', 'бампер', 'дтп'], p: [150, 180], dur: 'оценка по фото, срок - после осмотра' }
  ],

  // evening slots (posts schedule in config.json; hours are a placeholder)
  times: ['17:00', '17:30', '18:00', '18:30', '19:00', '19:30', '20:00'],

  quick: ['Можно записаться на вечер?', 'Сколько стоит диагностика?', 'Когда будет готова машина?', 'Где вы находитесь?'],

  intents: [
    { keys: ['готова', 'готов', 'статус', 'когда забрать', 'можно забирать', 'когда будет'],
      html: '<p>Статус машины приходит в Telegram сам: принята → диагностика → согласование → готова.</p>',
      buttons: [{ t: 'Статус в Telegram-боте', href: '../bot/', ext: true }] }
  ],

  text: {
    priceAll: 'Примерные цены 👇',
    priceDepends: ', точнее после осмотра',
    priceBook: 'Записать на точное время? Вечером тоже есть окна.',
    hoursWho: 'Сервис работает ',
    photosChip: 'Фото сервиса',
    photosIntro: 'Так выглядит работа на постах 👇',
    photosOutro: 'Время на посту закрепляем за вами.',
    bookAsk: 'Что делаем с машиной?',
    clsAsk: 'Какая машина?',
    clsLabel: 'Машина',
    btnSite: 'Запись на сайте',
    btnBot: 'Статус в Telegram-боте',
    afterBook: 'Напоминание и статус машины - в Telegram-боте.',
    commentAsk: 'Какая у вас машина?',
    leadsTitle: 'Заявок за вечер',
    onDuty: 'мастер-приёмщик на месте',
    confirmHello: ', добрый вечер!',
    pricePrefix: 'от ',
    clsLower: false,
    asideH1: 'Спросили «можно вечером?» - запись за минуту',
    asideLead: 'Цена, адрес и время на посту - без звонка.',
    asideList: '<li><b>Ответ</b> с ценой за 3 секунды</li><li><b>Запись</b> на точное время</li><li><b>Заявка</b> сразу у мастера</li>',
    asideHint: 'Нажмите «Смотреть сценарий». Демо, цены примерные, ник условный.'
  },

  works: [
    { src: '../img/diag.jpg', cap: 'Компьютерная диагностика' },
    { src: '../img/chassis.jpg', cap: 'Ходовая на подъёмнике' },
    { src: '../img/lift.jpg', cap: 'Работа на посту' },
    { src: '../img/body.jpg', cap: 'Кузовной ремонт: оценка по фото' }
  ],

  story: {
    img: '../img/chassis.jpg',
    text: 'Стучит подвеска? Диагностика ходовой ~1,5 часа',
    service: 'chassis',
    reply: 'А на кроссовер сколько?',
    cls: 1
  },

  post: {
    img: '../img/workshop.jpg',
    caption: 'Запись на точное время: ваш пост ждёт вас, без очереди у ворот. Уручье, Купревича 12/1.',
    likes: 37,
    comments: [{ u: 'dima.uruchye', t: 'а вечером можно?' }],
    comment: 'цена диагностики?',
    service: 'diag'
  },

  demo: {
    start: '18:12',
    autoText: 'Сколько стоит диагностика?',
    client: { name: 'Андрей', handle: 'andrei.passat', initials: 'А', phone: '+375 29 615-48-20' }
  },

  // demo leads (invented, for the master tab)
  leads: [
    { name: 'Сергей', handle: 'serg.astra', initials: 'С', src: 'direct', time: '17:40', svc: 'chassis', cls: 0, day: 1, at: '19:00',
      phone: '+375 29 703-11-58', status: 'new', quote: 'Стучит спереди справа, завтра вечером можно?' },
    { name: 'Ольга', handle: 'olga.rio', initials: 'О', src: 'comment', time: '17:16', svc: 'diag', cls: 0,
      status: 'new', quote: 'цена?', note: 'Получила цены в директ, пока без записи' },
    { name: 'Павел', handle: 'pavel.octavia', initials: 'П', src: 'story', time: '16:34', svc: 'chassis', cls: 1, day: 2, at: '18:30',
      phone: '+375 44 582-90-17', status: 'ok', quote: 'А на кроссовер сколько?' },
    { name: 'Игорь', handle: 'igor.logan', initials: 'И', src: 'direct', time: '16:08', svc: 'body', cls: 0,
      phone: '+375 33 240-66-91', status: 'no', quote: 'Вмятина на двери, сколько?', note: 'Попросили фото, клиент не ответил' }
  ]
};
