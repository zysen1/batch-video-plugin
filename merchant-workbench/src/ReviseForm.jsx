import { useState } from 'react'
import { ArrowUpRight, Check, Copy, FolderOpen } from 'lucide-react'
import { buildRevision, calendarEnd } from './reviseBrief.js'

const modes = [
  ['tiktok', 'TikTok'],
  ['youtube', 'YouTube Shorts'],
  ['calendar', '仅改期'],
]
const lines = [
  ['hook', '开场字幕', 'What catches your eye first?'],
  ['cta', '收尾字幕', 'Which one would you try?'],
]

export function ReviseForm({
  initial = 0,
  initialDate = '',
  copy,
  findProject,
  original,
  openOriginal,
  onChange,
}) {
  const [channel, setChannel] = useState(modes[initial]?.[0] || 'tiktok')
  const [drafts, setDrafts] = useState({})
  const [startDate, setDate] = useState(initialDate)
  const [state, setState] = useState('')
  const editing = channel !== 'calendar'
  const draft = drafts[channel] || {}
  const end = calendarEnd(startDate)
  const hasChange = Boolean(startDate || draft.hook?.trim() || draft.cta?.trim())
  const pending = state === 'pending'
  const selected = original && typeof openOriginal === 'function'
  let brief = '',
    error = ''
  try {
    brief = buildRevision({ channel, ...draft, startDate })
  } catch (err) {
    error = err.message
  }
  function change() {
    setState('')
    onChange?.()
  }
  async function submit(event) {
    event.preventDefault()
    if (!brief || pending) return
    setState('pending')
    try {
      setState((await copy(brief)) ? 'copied' : 'manual')
    } catch {
      setState('failed')
    }
  }
  return (
    <form className="revisionForm" onSubmit={submit}>
      {original?.title && (
        <div className="revisionSource">
          <FolderOpen size={16} />
          <span title={original.title}>{original.title}</span>
        </div>
      )}
      <div role="group" aria-label="选择要改的版本" className="revisionModes">
        {modes.map(([id, label]) => (
          <button
            key={id}
            type="button"
            aria-pressed={channel === id}
            disabled={pending}
            onClick={() => {
              if (channel !== id) {
                setChannel(id)
                change()
              }
            }}
          >
            {label}
          </button>
        ))}
      </div>
      <p className="muted">
        {editing
          ? '只填要改的部分。字幕用单行英文，留空保留原文。'
          : '只调整两个平台的运营日历，保留两条成片和原文案。'}
      </p>
      <div className="formFields">
        {editing &&
          (initial === 1 ? [...lines].reverse() : lines).map(([key, label, hint]) => (
            <label key={key}>
              <span className="revisionLabel">
                {label}
                <small className={draft[key]?.trim().length > 72 ? 'overLimit' : ''}>
                  {draft[key]?.trim().length || 0} / 72
                </small>
              </span>
              <textarea
                rows={1}
                aria-label={label}
                placeholder={'例如 ' + hint}
                value={draft[key] || ''}
                disabled={pending}
                onChange={(event) => {
                  setDrafts({ ...drafts, [channel]: { ...draft, [key]: event.target.value } })
                  change()
                }}
              />
            </label>
          ))}
        <label>
          七天排期首日
          {editing && <small>选填</small>}
          <input
            type="date"
            aria-label="七天排期首日"
            min="0001-01-01"
            max="9999-12-25"
            value={startDate}
            disabled={pending}
            onChange={(event) => {
              setDate(event.target.value)
              change()
            }}
          />
        </label>
        <div className="revisionDates">
          <span>
            {end
              ? '双平台排期至 ' + end + '（市场当地日期）'
              : editing
                ? '不选日期，沿用原排期'
                : '以目标市场当地日期为准'}
          </span>
          {startDate && (
            <button
              type="button"
              disabled={pending}
              onClick={() => {
                setDate('')
                change()
              }}
            >
              清除日期
            </button>
          )}
        </div>
      </div>
      {error && hasChange && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
      {state === 'failed' && (
        <div className="error" role="alert">
          复制未成功，可展开修改要求手动复制。
        </div>
      )}
      {brief && (
        <details className="revisionBrief">
          <summary>预览修改要求</summary>
          <p>{brief}</p>
        </details>
      )}
      <p className="muted" role="status">
        {state === 'copied'
          ? '已复制，回到原会话粘贴并发送。'
          : state === 'manual'
            ? '请手动复制下方文字，再到原会话粘贴并发送。'
            : '复制后在原会话发送，豆包会另存新版。'}
      </p>
      <div className="actions">
        <button className={state === 'copied' ? 'plain' : 'solid'} type="submit" disabled={!brief || pending}>
          {state === 'copied' ? <Check size={16} /> : <Copy size={16} />}
          {state === 'copied' ? '再次复制' : '复制修改要求'}
        </button>
        {['copied', 'manual', 'failed'].includes(state) && (
          <button className="solid" type="button" onClick={selected ? openOriginal : findProject}>
            {selected ? '打开原会话' : '找原会话'}
            <ArrowUpRight size={16} />
          </button>
        )}
      </div>
    </form>
  )
}

export default ReviseForm
