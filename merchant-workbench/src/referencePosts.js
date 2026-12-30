// Keep IDs and canonical paths aligned with original() in production/playbooks.py.
// Parse the raw path before a URL parser can resolve '..' or rewrite an authority.
const domains = {
  TikTok: /^(?:www\.|m\.)?tiktok\.com$/,
  YouTube: /^(?:(?:www\.|m\.)?youtube\.com|youtu\.be)$/,
  Instagram: /^(?:www\.)?instagram\.com$/,
  Facebook: /^(?:www\.|m\.)?facebook\.com$/,
  Pinterest: /^(?:www\.)?pinterest\.(?:com|co\.uk|de|jp)$/,
  Reddit: /^(?:www\.|old\.)?reddit\.com$/,
}
const supported = Object.keys(domains)
const sensitive =
  /token|auth|pass|secret|sign|session|credential|cookie|api.?key|(?:^|[_-])(?:key|sig|jwt|code|access)(?:$|[_-])/i
const facebookId = /^(?:[1-9]\d{4,21}|pfbid[A-Za-z0-9]{12,128})$/
const numericId = /^[1-9]\d{4,21}$/

function single(params, key) {
  const values = params.getAll(key)
  return values.length === 1 ? values[0] : ''
}

function canonical(platform, host, path, params) {
  switch (platform) {
    case 'YouTube': {
      const short = path.startsWith('/shorts/')
      const video =
        host === 'youtu.be'
          ? path.slice(1)
          : short
            ? path.slice(8)
            : path === '/watch'
              ? single(params, 'v')
              : ''
      if (/^[A-Za-z0-9_-]{11}$/.test(video))
        return [video, 'https://www.youtube.com/' + (short ? 'shorts/' : 'watch?v=') + video]
      break
    }
    case 'TikTok': {
      const match = /^\/@[A-Za-z0-9._]{1,32}\/video\/([1-9]\d{14,19})$/.exec(path)
      if (match) return [match[1], 'https://www.tiktok.com' + path]
      break
    }
    case 'Instagram': {
      const match = /^\/(reels?|p)\/([A-Za-z0-9_-]{5,32})$/.exec(path)
      if (match)
        return [match[2], 'https://www.instagram.com/' + (match[1] === 'p' ? 'p/' : 'reel/') + match[2] + '/']
      break
    }
    case 'Facebook': {
      const base = 'https://www.facebook.com'
      const post = /^\/([A-Za-z0-9.]{1,80})\/posts\/([A-Za-z0-9]+)$/.exec(path)
      if (
        post &&
        facebookId.test(post[2]) &&
        !/^(groups|events|people|login|share|search|redirect|\.|\.\.)$/i.test(post[1])
      )
        return [post[2], base + path]
      const video = /^\/(?:reel|[A-Za-z0-9]{1,80}\/videos)\/([1-9]\d{4,21})$/.exec(path)
      if (video) return [video[1], base + path]
      if (path === '/watch') {
        const id = single(params, 'v')
        if (numericId.test(id)) return [id, base + '/watch/?v=' + id]
      }
      if (path === '/permalink.php' || path === '/story.php') {
        const postId = single(params, 'story_fbid')
        const owner = single(params, 'id')
        if (facebookId.test(postId) && numericId.test(owner))
          return [postId, base + '/permalink.php?story_fbid=' + postId + '&id=' + owner]
      }
      break
    }
    case 'Pinterest': {
      const pin = /^\/pin\/(?:[A-Za-z0-9_-]{1,200}--)?([1-9]\d{4,21})$/.exec(path)
      if (pin) return [pin[1], 'https://www.pinterest.com/pin/' + pin[1] + '/']
      break
    }
    case 'Reddit': {
      const thread =
        /^\/r\/([A-Za-z0-9_]{2,32})\/comments\/([a-z0-9]{4,12})(?:\/[A-Za-z0-9_-]{1,250})?$/.exec(path)
      if (thread) return [thread[2], 'https://www.reddit.com/r/' + thread[1] + '/comments/' + thread[2] + '/']
      break
    }
  }
}

export function referencePosts(text = '', networks = supported) {
  if (typeof text !== 'string') throw Error('请逐行粘贴公开原帖链接。')
  if (!Array.isArray(networks) || !networks.length || networks.some((n) => !supported.includes(n)))
    throw Error('请重新选择热点平台。')
  const posts = []
  const seen = new Set()
  for (const [i, line] of text.split(/\r\n?|\n/).entries()) {
    const raw = line.trim()
    if (!raw) continue
    const fail = (message) => {
      throw Error('第 ' + (i + 1) + ' 行' + message)
    }
    if (raw.length > 1500) fail('链接过长，请复制原帖的简短网址。')
    if (/[^\x21-\x7e]|[\\<>"'`]/.test(raw)) fail('含空格或异常字符，请每行只粘贴一个链接。')
    const parts = /^https:\/\/([^/?#]+)(\/[^?#]*)?(?:\?([^#]*))?(?:#(.*))?$/i.exec(raw)
    if (!parts) fail('请使用公开的 HTTPS 原帖链接。')
    const [, authority, pathname = '', query = '', fragment = ''] = parts
    const host = authority.toLowerCase()
    const platform = supported.find((name) => domains[name].test(host))
    if (!platform) fail('请使用六个平台的原帖直链，去掉登录信息、端口或跳转短链。')
    if (query.startsWith('?')) fail('查询参数格式有误，请重新复制原帖链接。')
    if (query.split('&').length > 32) fail('参数过多，请去掉跟踪参数。')
    let decoded
    try {
      decoded = decodeURIComponent(query + '#' + fragment)
    } catch {
      fail('参数编码无效，请重新复制原帖链接。')
    }
    if (/[\x00-\x1f\x7f-\x9f\\\u200b-\u200f\u202a-\u202e\u2066-\u2069]|:\/\/|%[\da-f]{2}/i.test(decoded))
      fail('含异常编码或嵌套链接，请去掉额外参数。')
    if (decoded.split(/[?#&;]/).some((field) => sensitive.test(field.split('=', 1)[0])))
      fail('含敏感参数，请使用不含登录凭据的公开链接。')
    const result = canonical(platform, host, pathname.replace(/\/$/, ''), new URLSearchParams(query))
    if (!result) fail('请粘贴 ' + platform + ' 可公开访问的单条原帖链接。')
    if (!networks.includes(platform)) fail('来自 ' + platform + '，请先选择该平台或移除这条链接。')
    const [id, url] = result
    const key = platform + ':' + id
    if (seen.has(key)) continue
    if (posts.length >= 12) fail('超出上限，去重后最多保留 12 条原帖。')
    seen.add(key)
    posts.push({ platform, url })
  }
  return posts
}
