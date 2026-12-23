import { openDatabase, provision } from './store.mjs'

process.umask(0o077)
const [action, label, output] = process.argv.slice(2)
let db
try {
  if (process.argv.length !== (action === 'revoke' ? 4 : 5)) throw Error('ARGS')
  db = openDatabase(process.env.PROJECT_DATA_DIR, action === 'add')
  provision(db, action, label, output)
} catch {
  process.stderr.write('操作失败，请检查账户、数据目录权限和新凭据输出路径。\n')
  process.exitCode = 1
} finally {
  db?.close()
}
