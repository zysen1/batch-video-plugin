import { demo, markets, safeUrl } from './domain.js'

// Operator labels stay separate from every customer-facing draft.
const templates = {
  ads: ['广告文案', ['场景', '细节', '顾虑'], '三版各试一个角度，保持出价、人群和商品页一致。'],
  creator: [
    '达人合作',
    ['达人私信', '合作简报'],
    '先核对对方的内容风格。寄样、报酬、投放授权和披露方式需另行确认。',
  ],
  email: [
    '顾客邮件',
    ['欢迎', '弃购', '购后'],
    '只发给同意接收的人。用邮件系统补齐发件人信息、对应链接和退订入口。',
  ],
  reply: [
    '客户回复',
    ['询价', '查物流', '退换货'],
    '逐笔核对实际订单和店铺政策。客户资料仅在官方私信或订单页处理。',
  ],
  wholesale: [
    '批发合作',
    ['开发信', '跟进'],
    '核实联系人、合作背景和触达许可。发送前加上企业签名、地址和退订方式。',
  ],
  seo: ['商品页', ['标题与描述', '常见问题'], '只保留能在商品页上核实的内容，检查搜索结果预览。'],
  ugc: [
    '短视频口播',
    ['真人演示', '日常开箱'],
    '按 15 秒试读，使用实物实拍。品牌合作需披露，别代替达人讲体验。',
  ],
}

const clean = (s) => (typeof s === 'string' ? s.replace(/\s+/gu, ' ').trim() : '')
const kana = /[ぁ-ゖァ-ヺ]/u
const han = /\p{Script=Han}/u

function readable(s, market) {
  if (!s || /[<>]/u.test(s)) return false
  if (market === 'JP') return !han.test(s) || kana.test(s)
  return !han.test(s) && !kana.test(s)
}

// Match the product noun, never a feature, audience, URL or brand. An accessory
// such as a "water bottle brush" must not inherit a drinking scene.
const occasions = [
  {
    noun: /(?:理线器|收线器|線材整理盒|ケーブルホルダー|ケーブルオーガナイザー|\b(?:(?:cable|cord) (?:organi[sz]er|holder|wrap|clip)s?|Kabelhalter|Kabelorganizer))$/iu,
    US: 'You reach for a charger and pull out three cables. Sound familiar?',
    GB: 'One charger, three tangled leads. All you wanted was the one at the bottom.',
    DE: 'Du brauchst nur ein Ladekabel. Und ziehst gleich drei aus der Tasche.',
    JP: '充電ケーブルを1本取り出したら、なぜか3本ついてきた。そんな朝に。',
  },
  {
    noun: /(?:化妆包|洗漱包|ポーチ|\b(?:(?:makeup|toiletry|cosmetic|wash) bags?|Kulturbeutel|Kosmetiktasche))$/iu,
    US: 'You have five minutes to check out. Where did your lip balm go?',
    GB: 'One last check of the hotel bathroom. Have you packed your toothbrush?',
    DE: 'Der Zug fährt gleich. Wo ist jetzt der Lippenbalsam?',
    JP: 'チェックアウトまであと5分。リップはどこに入れたっけ？',
  },
  {
    noun: /(?:礼品?纸?盒|禮盒|ギフトボックス|プレゼントボックス|\bgift[- ]?box(?:es)?|\bgeschenk(?:box|schachtel))$/iu,
    US: 'Watch their face in that split second before they open the box.',
    GB: 'The card’s written, the ribbon’s cut. Time to put the finishing touch on their present.',
    DE: 'Die Karte ist geschrieben. Jetzt fehlt nur noch die passende Schachtel fürs Geschenk.',
    JP: '手書きのカードを添えて。箱を開ける前のひとときも、贈りものに。',
  },
  {
    noun: /(?:收纳[盒箱篮柜袋]|收納[盒箱籃櫃袋]|収納(?:ケース|ボックス|かご)|\b(?:storage (?:box(?:es)?|bins?|baskets?|containers?)|(?:drawer|desk|closet) organi[sz]ers?)|\b(?:aufbewahrungs(?:box|korb)|schubladenorganizer))$/iu,
    US: 'Five minutes before guests arrive. Where do all the little things go?',
    GB: 'A friend’s popping round in five minutes. Time to clear the clutter.',
    DE: 'In fünf Minuten kommt Besuch. Wohin mit dem ganzen Kleinkram?',
    JP: '友だちが来るまであと5分。散らかった小物、どこにしまう？',
  },
  {
    noun: /(?:双肩包|後背包|背包|リュック(?:サック)?|バックパック|\b(?:backpacks?|rucksacks?|daypacks?))$/iu,
    US: 'Keys, wallet, one last check by the door. What are you packing today?',
    GB: 'The train leaves in twenty minutes. What’s going in your bag?',
    DE: 'Noch zwanzig Minuten bis zum Zug. Was packst du heute ein?',
    JP: '電車の時間まであと20分。今日は何を背負って出かけよう？',
  },
  {
    noun: /(?:卫衣|衬衫|夹克|连衣裙|外套|毛衣|T恤(?:衫)?|シャツ|パーカー|ワンピース|ジャケット|\b(?:t-?shirts?|hoodies?|shirts?|dresses|dress|jackets?|sweaters?|jumpers?|hemd|kleid|jacke|pullover))$/iu,
    US: 'Brunch at eleven. A closet full of clothes. What are you wearing?',
    GB: 'Meeting friends for lunch? Start with the outfit.',
    DE: 'Gleich geht’s zum Brunch. Schon eine Idee, was du anziehst?',
    JP: '休日のランチ、何を着ていこう？ 鏡の前で、今日の一着を。',
  },
  {
    noun: /(?:充电(?:器|宝|线)|数据线|充電器|モバイルバッテリー|充電ケーブル|\b(?:chargers?|charging cables?|power ?banks?|usb[- ]?c cables?|ladegerät|ladekabel))$/iu,
    US: 'The low battery alert just popped up. And your day’s barely started.',
    GB: 'Low battery before the morning train. Did you pack your charger?',
    DE: 'Der Akku ist fast leer, der Tag hat kaum angefangen. Hast du alles zum Laden dabei?',
    JP: '朝の電車を待つ間に、もう充電が切れそう。充電グッズ、持ってきた？',
  },
  {
    noun: /(?:手机[壳套]|手機[殼套]|スマホケース|\b(?:phone cases?|handyhülle|smartphone[- ]?hülle))$/iu,
    US: 'Your phone is face down on the café table. Which case gives it away?',
    GB: 'Three phones on the café table. Which case is yours?',
    DE: 'Drei Handys auf dem Cafétisch. An welcher Hülle erkennst du deins?',
    JP: 'カフェのテーブルに並んだスマホ。あなたの目印は、どんなケース？',
  },
  {
    noun: /(?:水[杯壶瓶]|保温[杯壶瓶]|随行杯|咖啡杯|马克杯|水筒|タンブラー|保温ボトル|マグカップ|\b(?:water bottles?|travel mugs?|coffee mugs?|tumblers?|trinkflasche|isolierflasche|thermobecher|kaffeebecher))$/iu,
    US: 'Shoes on, keys in hand. One last stop at the kitchen sink for a refill.',
    GB: 'Coat on, keys in hand. One last refill before you head out.',
    DE: 'Jacke an, Schlüssel in der Hand. Noch einmal auffüllen, dann geht’s los.',
    JP: '玄関で靴を履く前に、キッチンでいつもの一杯を。',
  },
  {
    noun: /(?:牵引[绳带]|遛狗绳|犬用リード|\b(?:dog (?:leash|lead|harness)(?:es|s)?|hundeleine|hundegeschirr))$/iu,
    US: 'One step toward the front door and the tail starts wagging. Walk time?',
    GB: 'You reach for your coat. A tail starts wagging. Time for walkies?',
    DE: 'Du greifst zur Jacke, schon wedelt dein Hund. Zeit für die nächste Runde?',
    JP: '玄関に向かうと、しっぽがふりふり。そろそろお散歩の時間かな？',
  },
  {
    noun: /(?:(?:宠物|猫咪?|狗狗?|犬用)玩具|[犬猫]用おもちゃ|\b(?:(?:pet|cat|dog) toys?|hunde?spielzeug|katzenspielzeug))$/iu,
    US: 'Laptop closed. A pair of eyes is already asking, “Playtime?”',
    GB: 'Work’s finished. Someone’s been waiting all afternoon for a game.',
    DE: 'Laptop zu. Zwei Augen schauen dich an. Zeit zum Spielen?',
    JP: 'パソコンを閉じたら、待ってましたとばかりのまなざし。さあ、遊ぼう。',
  },
]

function sceneFor(p, market) {
  for (const value of [p.enName, p.name]) {
    const title = clean(value)
      .normalize('NFKC')
      .split(/\s*(?:[|·,，(（]|\s[-–—]\s|\s+\d)/u)[0]
      .trim()
    const found = occasions.find(({ noun }) => noun.test(title))
    if (found) return found[market]
  }
  return ''
}

// Only a fully matching built-in example may use the prewritten bottle scenes.
function inputs(p, market) {
  const sample = ['id', 'sku', 'name', 'brand', 'enName', 'facts'].every((key) => p[key] === demo[key])
  const label = [p.enName, p.name].map(clean).find((s) => readable(s, market))
  const brand = clean(p.brand)
  const fold = (s) => s.normalize('NFKC').toLowerCase()
  const includeBrand = readable(brand, market) && label && !fold(label).includes(fold(brand))
  const name = label ? [includeBrand && brand, label].filter(Boolean).join(' ') : ''
  const raw = clean(p.offerPrice)
  const price =
    /^(?=.*\d)(?:(?:US|USD|GBP|EUR|JPY|[$£€¥￥])\s*)?[$£€¥￥]?[\d .,']+(?:\s*(?:USD|GBP|EUR|JPY|[$£€¥￥]|円))?$/iu.test(
      raw,
    )
      ? raw
      : ''
  const page = clean(p.url)
  const link =
    page && safeUrl(page) && !/[?&](?:token|password|secret|key|access_token)=/iu.test(page)
      ? new URL(page).href
      : ''
  // Specs are opt-in, already-localised facts. Do not insert private costing notes,
  // untranslated descriptions or instructions from other product fields.
  const specs = cleanFacts(p.facts, market)
  return { sample, name, price, link, specs, scene: sceneFor(p, market) }
}

function cleanFacts(facts, market) {
  const raw = Array.isArray(facts) ? facts : typeof facts === 'string' ? facts.split(/\r?\n/) : []
  return [
    ...new Set(
      raw.map(clean).filter((s) => {
        if (!readable(s, market) || s.length > 90) return false
        if (
          /(?:cost|margin|profit|cogs|lieferant|kosten|marge|gewinn|原価|利益|入れ値|https?:|@|[$£€¥￥])/iu.test(
            s,
          )
        )
          return false
        const metric = /^[\d\s.,×x/°%-]+(?:mg|g|kg|mm|cm|m|ml|cl|l|w|v|mah|oz|in|lb|ft)$/iu.test(s)
        if (metric) return true
        if (market === 'JP') return kana.test(s)
        const german =
          /[äöüß]|\b(?:mit|ohne|für|und|aus|in der|ausklappbar|faltbar|breite|höhe|länge|durchmesser|farbe|stück)\b/iu.test(
            s,
          )
        return market === 'DE' ? german : !german
      }),
    ),
  ].slice(0, 2)
}

const lines = (...values) => values.filter(Boolean).join('\n')

function english({ sample, name, price, specs, link, scene }, uk) {
  const n = name || '[product name]'
  const volume = uk ? '600 ml' : '600 mL'
  const bag = uk ? 'rucksack' : 'backpack'
  const unit = uk ? 'millimetres' : 'millimeters'
  const cart = uk ? 'basket' : 'cart'
  const shipping = uk ? 'delivery' : 'shipping'
  const cap = uk ? 'screw-top lid' : 'screw-on lid'
  const detail = sample ? `${volume} · Glacier Blue · Folding carry handle` : specs.join(' · ')
  const item = [n, price].filter(Boolean).join('  ·  ')
  const more = link ? `View details → ${link}` : 'View product details'
  const show = sample
    ? 'Flip the handle up as you head out, then fold it down when you get to your desk.'
    : 'Show one small detail up close, then show what it does in context.'
  const fact = sample ? 'The carry handle folds flat against the lid.' : detail
  const prompt = sample
    ? `Will it fit the side pocket of your ${bag}?`
    : 'What would you look for before choosing?'
  const size = sample
    ? 'Measure the pocket first. The bottle is 77 mm across and 243 mm tall.'
    : 'Compare the details with what you need. If something’s missing, ask us before you order.'
  const points = sample ? `${volume}, ${cap}, 77 mm across and 243 mm tall.` : detail
  const label = sample ? `${n} in Glacier Blue, ${volume}` : n
  const commute = uk
    ? 'The train to work on Friday. A walk in the hills on Saturday.'
    : 'Friday morning on the train. Saturday morning on the trail.'
  return {
    ads: [
      lines(
        sample ? commute : scene || 'What would you try first?',
        item,
        sample ? 'Lift the handle to carry it. Fold it down at your desk.' : detail,
        more,
      ),
      lines(
        sample ? 'One finger under the handle and you’re out the door.' : 'Take a closer look.',
        item,
        detail,
        more,
      ),
      lines(prompt, size, item, more),
    ],
    creator: [
      lines(
        'Hi! Would you be open to a short video collaboration?',
        `We’d like to feature ${n} in a moment from your usual routine. ${sample ? 'Think packing for a walk, with a close-up of the folding handle.' : 'You’d choose the setting and tell it in your own words.'}`,
        'Could you share your rates and availability for one vertical video?',
      ),
      lines(
        `Creative brief · ${n}`,
        'One 15-second vertical video, 9:16.',
        `Opening · ${prompt}`,
        `Demo · ${show}`,
        detail,
        'Close · Invite viewers to check the details.',
        'Use your own words and disclose the partnership. Please agree on fees and usage rights with us before filming.',
      ),
    ],
    email: [
      lines(
        `Subject: A closer look at ${n}`,
        '\nThanks for joining us!',
        sample
          ? 'One detail to start with: the handle lifts for the walk to the station and folds down when you arrive.'
          : 'Here’s a quick look at the details. If you’d like to check anything before you choose, just reply.',
        detail,
        more,
      ),
      lines(
        `Subject: Still thinking about ${n}?`,
        '\nTake your time.',
        sample
          ? `${prompt} ${size}`
          : 'Need a hand deciding? Reply with your question and we’ll help you check.',
        `Return to your ${cart} → [${cart} link]`,
      ),
      lines(
        `Subject: Getting started with ${n}`,
        '\nThanks for your order!',
        sample
          ? 'When your bottle arrives, try lifting the handle to carry it and folding it down to set it aside.'
          : 'When your order arrives, check the item against your order details.',
        'Have a question? Reply here and tell us what you’d like to check.',
      ),
    ],
    reply: [
      lines(
        'Thanks for asking!',
        price
          ? `The price for ${n} is ${price}.`
          : `Which version of ${n} are you interested in? We can check the current price for you.`,
        price ? `What country should we check ${shipping} for?` : link,
      ),
      lines(
        `Thanks for getting in touch about ${n}. Sorry for the uncertainty.`,
        'Could you send us your order number in a private message? We’ll check the latest tracking update. Please leave out payment details.',
      ),
      lines(
        `We can help you check the return or exchange options for ${n}.`,
        'Please send your order number privately and let us know whether you’d prefer a return or an exchange. We’ll check which options apply before you send anything back.',
      ),
    ],
    wholesale: [
      lines(
        `Subject: Would ${n} suit your range?`,
        '\nHello,',
        `I’m getting in touch about stocking ${n}.`,
        points,
        'Would a one-page overview with wholesale pricing and minimum quantities be useful?',
        'If you’d prefer no further emails, just let me know.',
      ),
      lines(
        `Subject: A quick follow-up on ${n}`,
        '\nHello,',
        'Would it help if I sent the product specifications and order terms for your buying team to review?',
        'If it’s not a fit, let me know and I won’t follow up again.',
      ),
    ],
    seo: [
      lines(
        `Page title\n${label}`,
        '\nMeta description',
        sample
          ? `Explore the ${label}. Lift the carry handle for the commute and fold it down at your desk. Includes a ${cap}.`
          : [`Explore ${n}.`, detail, 'Check product details before you order.'].filter(Boolean).join(' '),
      ),
      lines(
        n,
        sample ? '\nHow much does it hold?' : '\nWhat details can I check?',
        sample ? volume : detail || 'Ask us for the exact specification you need before ordering.',
        sample ? '\nHow big is the bottle?' : '\nHow do I check the price?',
        sample
          ? '77 mm in diameter and 243 mm tall.'
          : price || 'Contact us to confirm the current price for your selection.',
      ),
    ],
    ugc: [
      lines(
        `0–3s   ${prompt}`,
        `3–7s   ${sample ? `Let’s check. It’s 77 ${unit} across.` : 'Let’s see it in use.'}`,
        `7–12s   ${fact || 'Now watch that same step up close.'}`,
        `12–15s   That’s the ${n}.`,
      ),
      lines(
        `0–3s   What’s in the box?`,
        `3–7s   It’s the ${n}.`,
        `7–12s   ${sample ? 'Here’s the handle. Lift it up, then fold it right back down.' : 'Let’s look at the details from another angle.'}`,
        `12–15s   ${sample ? `${volume}, in Glacier Blue.` : 'What should we try first?'}`,
      ),
    ],
  }
}

function german({ sample, name, price, specs, link, scene }) {
  const n = sample ? 'VELA Isolierflasche' : name || '[Produktname]'
  const detail = sample ? '600 ml · Gletscherblau · Klappbarer Tragebügel' : specs.join(' · ')
  const item = [n, price].filter(Boolean).join('  ·  ')
  const more = link ? `Details ansehen → ${link}` : 'Produktdetails ansehen'
  const hook = sample
    ? 'Passt die Flasche in die Seitentasche deines Rucksacks?'
    : 'Worauf achtest du bei der Auswahl?'
  const demoLine = sample
    ? 'Klapp den Bügel zum Tragen hoch und am Schreibtisch wieder herunter.'
    : 'Zeig ein Detail aus der Nähe und danach, wie es im Alltag funktioniert.'
  const dims = '77 mm Durchmesser, 243 mm Höhe.'
  return {
    ads: [
      lines(
        sample
          ? 'Freitags in die Bahn, samstags auf den Wanderweg.'
          : scene || 'Was würdest du zuerst ausprobieren?',
        item,
        sample ? demoLine : detail,
        more,
      ),
      lines(
        sample
          ? 'Ein Griff, der sich flach auf den Deckel klappen lässt.'
          : 'Schau dir die Details aus der Nähe an.',
        item,
        detail,
        more,
      ),
      lines(
        hook,
        sample
          ? `Miss kurz nach. ${dims}`
          : 'Vergleiche die Angaben mit deinen Wünschen. Bei Fragen helfen wir dir gerne weiter.',
        item,
        more,
      ),
    ],
    creator: [
      lines(
        'Hallo! Hättest du Lust auf eine Zusammenarbeit?',
        `Wir möchten ${n} in einem kurzen Video aus deinem Alltag zeigen.`,
        sample
          ? 'Zum Beispiel beim Packen für eine Wanderung, mit einer Nahaufnahme vom Tragebügel.'
          : 'Ort und Erzählweise kannst du selbst wählen.',
        'Was würdest du für ein Hochkantvideo berechnen und wann hättest du Zeit?',
      ),
      lines(
        `Videobriefing · ${n}`,
        'Ein Hochkantvideo, 15 Sekunden, 9:16',
        `Einstieg · ${hook}`,
        `Vorführung · ${demoLine}`,
        detail,
        'Abschluss · Verweise auf die Produktdetails.',
        'Bitte kennzeichne die Werbung. Honorar und Nutzungsrechte stimmen wir vor dem Dreh ab.',
      ),
    ],
    email: [
      lines(
        `Betreff: Entdecke ${n}`,
        '\nSchön, dass du dabei bist!',
        sample
          ? 'Auf dem Weg zur Bahn trägst du die Flasche am Bügel. Am Schreibtisch klappst du ihn einfach herunter.'
          : 'Hier findest du die wichtigsten Angaben auf einen Blick. Bei Fragen antworte einfach auf diese E-Mail.',
        detail,
        more,
      ),
      lines(
        `Betreff: Noch Fragen zu ${n}?`,
        '\nLass dir Zeit bei der Entscheidung.',
        sample ? `${hook} ${dims}` : 'Wenn dir noch eine Angabe fehlt, antworte einfach auf diese E-Mail.',
        'Zurück zum Warenkorb → [Warenkorb-Link]',
      ),
      lines(
        `Betreff: Deine Bestellung · ${n}`,
        '\nVielen Dank für deine Bestellung!',
        sample ? demoLine : 'Prüfe bei der Lieferung, ob der Artikel deiner Bestellung entspricht.',
        'Bei Fragen kannst du direkt auf diese E-Mail antworten.',
      ),
    ],
    reply: [
      lines(
        `Vielen Dank für Ihre Anfrage zu ${n}.`,
        price
          ? `Der Preis beträgt ${price}. Für welches Land dürfen wir die Versandkosten prüfen?`
          : 'Für welche Variante interessieren Sie sich? Wir prüfen gern den aktuellen Preis.',
      ),
      lines(
        `Es tut uns leid, dass der Lieferstatus Ihrer Bestellung von ${n} unklar ist.`,
        'Bitte senden Sie uns Ihre Bestellnummer per Privatnachricht. Wir prüfen dann die Sendungsverfolgung. Zahlungsdaten benötigen wir nicht.',
      ),
      lines(
        `Gern prüfen wir, welche Möglichkeiten Sie bei ${n} haben.`,
        'Bitte schicken Sie uns die Bestellnummer per Privatnachricht und teilen Sie uns mit, ob Sie eine Rückgabe oder einen Umtausch wünschen. Warten Sie bitte mit dem Rückversand auf unsere Antwort.',
      ),
    ],
    wholesale: [
      lines(
        `Betreff: ${n} für Ihr Sortiment?`,
        '\nGuten Tag,',
        'wir möchten Ihnen einen Artikel für Ihr Sortiment vorstellen.',
        detail,
        'Dürfen wir Ihnen eine kurze Übersicht mit Einkaufspreisen und Mindestmengen zusenden?',
        'Wenn Sie keine weiteren Nachrichten wünschen, genügt eine kurze Antwort.',
      ),
      lines(
        `Betreff: Rückfrage zu ${n}`,
        '\nGuten Tag,',
        'wären die Produktdaten und Bestellkonditionen für Ihren Einkauf hilfreich?',
        'Falls Sie kein Interesse haben, geben Sie uns kurz Bescheid. Dann melden wir uns nicht mehr.',
      ),
    ],
    seo: [
      lines(
        `Seitentitel\n${sample ? n + ' in Gletscherblau, 600 ml' : n}`,
        '\nMeta-Beschreibung',
        sample
          ? 'Die VELA Isolierflasche in Gletscherblau fasst 600 ml. Der Tragebügel lässt sich flach auf den Schraubdeckel klappen.'
          : lines(n, detail, 'Prüfe vor der Bestellung die Produktangaben.').replaceAll('\n', ' '),
      ),
      lines(
        n,
        sample ? '\nWie viel passt in die Flasche?' : '\nWelche Angaben gibt es zum Artikel?',
        sample ? '600 ml.' : detail || 'Frage uns vor der Bestellung nach den gewünschten Angaben.',
        sample ? '\nWie groß ist die Flasche?' : '\nWie erfahre ich den Preis?',
        sample ? dims : price || 'Wir nennen dir gern den aktuellen Preis für deine Auswahl.',
      ),
    ],
    ugc: [
      lines(
        `0–3 s   ${hook}`,
        `3–7 s   ${sample ? 'Einmal nachmessen. Sie hat 77 Millimeter Durchmesser.' : 'Schauen wir uns das in Aktion an.'}`,
        `7–12 s   ${sample ? 'Den Bügel kann ich zum Verstauen herunterklappen.' : detail || 'Hier siehst du den Handgriff noch einmal aus der Nähe.'}`,
        `12–15 s   ${n}.`,
      ),
      lines(
        '0–3 s   Was steckt im Paket?',
        `3–7 s   Heute packen wir ${sample ? 'die ' : ''}${n} aus.`,
        `7–12 s   ${sample ? 'Den Bügel hochklappen und wieder flach auf den Deckel legen.' : 'Schauen wir uns das von allen Seiten an.'}`,
        `12–15 s   ${sample ? '600 Milliliter in Gletscherblau.' : 'Was sollen wir zuerst ausprobieren?'}`,
      ),
    ],
  }
}

function japanese({ sample, name, price, specs, link, scene }) {
  const n = sample ? 'VELA 保温ボトル' : name || '[商品名を入力]'
  const detail = sample ? '600mL・グレイシャーブルー・折りたたみ式ハンドル' : specs.join('・')
  const item = [n, price].filter(Boolean).join('　')
  const more = link ? `商品を詳しく見る → ${link}` : '商品を詳しく見る'
  const hook = sample ? 'リュックのサイドポケットに入るかな？' : '選ぶとき、どこを見ますか？'
  const action = sample
    ? '持ち歩くときはハンドルを起こして、デスクではパタンと倒すだけ。'
    : '手元に寄って、使い方が伝わる場面を一つ見せてください。'
  const dims = '直径77mm、高さ243mmです。'
  return {
    ads: [
      lines(
        sample ? '金曜は通勤電車に。土曜は山道へ。' : scene || '手にしたら、まず何を試してみたいですか？',
        item,
        sample ? action : detail,
        more,
      ),
      lines(
        sample ? '使わないときは、ハンドルをふたの上にすっきり収納。' : '気になるところを、もう少し近くで。',
        item,
        detail,
        more,
      ),
      lines(
        hook,
        sample
          ? `ボトルは${dims}ポケットの幅と比べてみてください。`
          : 'ご注文前に気になる点があれば、お気軽にご相談ください。',
        item,
        more,
      ),
    ],
    creator: [
      lines(
        'はじめまして。ショート動画の制作についてご相談です。',
        `「${n}」を普段の生活の中でご紹介いただけませんか。`,
        sample
          ? '例えば、散歩の支度をしながらハンドルの動きを見せるような場面を考えています。'
          : '撮影場所や表現はお任せします。',
        '縦型動画1本のご料金と、撮影可能な時期をお聞かせいただけますか。',
      ),
      lines(
        `撮影のご相談　${n}`,
        '縦型動画1本（15秒、9:16）',
        `冒頭　${hook}`,
        `実演　${action}`,
        detail,
        '最後に、商品詳細への案内をお願いします。',
        '広告であることを明記してください。報酬や二次利用の範囲は撮影前に確認します。',
      ),
    ],
    email: [
      lines(
        `件名　${n}のご紹介`,
        '\nメールマガジンへのご登録ありがとうございます。',
        sample
          ? '駅までの道ではハンドルを起こして手に提げ、デスクに着いたらふたの上に倒せます。'
          : '気になる点がございましたら、このメールにご返信ください。',
        detail,
        more,
      ),
      lines(
        `件名　${n}について、ご不明な点はありませんか？`,
        '\nどうぞごゆっくりご検討ください。',
        sample
          ? `サイズ選びのご参考に。ボトルは${dims}`
          : 'ご質問がございましたら、このメールにご返信ください。',
        'カートに戻る → [カートのリンク]',
      ),
      lines(
        `件名　${n}をご注文いただきありがとうございます`,
        '\n商品がお手元に届きましたら、ご注文内容とお間違いがないかご確認ください。',
        sample && action,
        'ご不明な点は、このメールへの返信でお問い合わせいただけます。',
      ),
    ],
    reply: [
      lines(
        `「${n}」についてお問い合わせいただきありがとうございます。`,
        price
          ? `価格は${price}です。送料をお調べしますので、お届け先の国をお知らせいただけますか。`
          : 'ご希望の種類をお知らせいただけますか。現在の価格をお調べします。',
      ),
      lines(
        `「${n}」のお届け状況について、ご心配をおかけしております。`,
        '追跡情報を確認いたしますので、個別メッセージでご注文番号をお知らせいただけますか。お支払い情報は不要です。',
      ),
      lines(
        `「${n}」の返品・交換について確認いたします。`,
        '個別メッセージでご注文番号と、返品・交換のどちらをご希望かお知らせください。対応方法をご案内するまで、返送はお待ちください。',
      ),
    ],
    wholesale: [
      lines(
        `件名　「${n}」のお取り扱いについて`,
        '\n仕入れご担当者様',
        '貴店でのお取り扱いをご検討いただきたく、ご連絡いたしました。',
        detail,
        '卸価格と最小発注数をまとめた資料をお送りしてもよろしいでしょうか。',
        '今後のご案内が不要な場合は、その旨をご返信ください。',
      ),
      lines(
        `件名　「${n}」の商品資料について`,
        '\n仕入れご担当者様',
        '先日ご案内した商品の仕様やお取引条件について、資料をご希望でしょうか。',
        'ご不要でしたら、以後のご案内は控えますのでお知らせください。',
      ),
    ],
    seo: [
      lines(
        `ページタイトル\n${sample ? n + ' 600mL グレイシャーブルー' : n}`,
        '\nメタディスクリプション',
        sample
          ? 'VELAの600mL保温ボトル。グレイシャーブルーのボトルに、折りたたみ式ハンドルと回して開けるふたを備えています。通勤や休日の散歩に。'
          : `${n}。${detail ? detail + '。' : ''}ご注文前に商品の詳細をご確認ください。`,
      ),
      lines(
        n,
        sample ? '\n容量はどのくらいですか？' : '\nどんな商品ですか？',
        sample ? '600mLです。' : detail || '詳しい仕様については、ご注文前にお問い合わせください。',
        sample ? '\n本体の大きさは？' : '\n価格を確認するには？',
        sample ? dims : price || 'ご希望の種類をお知らせいただければ、現在の価格をご案内します。',
      ),
    ],
    ugc: [
      lines(
        `0〜3秒　${hook}`,
        `3〜7秒　${sample ? '測ってみると、直径は77ミリ。' : '実際に使うところを見てみましょう。'}`,
        `7〜12秒　${sample ? 'このハンドル、倒すとふたの上に収まります。' : detail || '手元に寄ると、こんな感じです。'}`,
        `12〜15秒　${n}です。`,
      ),
      lines(
        '0〜3秒　箱の中身は？',
        `3〜7秒　中に入っていたのは、${n}。`,
        `7〜12秒　${sample ? 'ハンドルを起こして、パタンと倒せます。' : 'くるっと回して、細かいところも見てみましょう。'}`,
        `12〜15秒　${sample ? '色はグレイシャーブルー。容量は600ミリリットル。' : '次は何を試してみましょうか？'}`,
      ),
    ],
  }
}

export function compose(product, market, kind, option = '') {
  if (!Object.hasOwn(templates, kind)) throw new RangeError('请选择文案类型')
  if (!Object.hasOwn(markets, market)) throw new RangeError('请选择目标市场')
  const [heading, options, tip] = templates[kind]
  const index = Math.max(0, options.indexOf(option))
  const data = inputs(product || {}, market)
  const generate = market === 'JP' ? japanese : market === 'DE' ? german : english
  const text = generate(data, market === 'GB')[kind][index]
  const note = [
    !data.name && '请补上目标市场商品名。',
    kind === 'email' && index === 1 && '请替换方括号里的购物车链接。',
    tip,
  ]
    .filter(Boolean)
    .join('')
  return { title: `${heading} · ${options[index]}`, text, note, options: [...options] }
}
