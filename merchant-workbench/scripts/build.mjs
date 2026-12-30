// Ship exactly the two-pane merchant homepage previewed locally.
import { copyFile, readFile } from 'node:fs/promises'
import { execFileSync } from 'node:child_process'
import './desk.mjs'

const { version } = JSON.parse(await readFile('package.json', 'utf8'))
execFileSync('python3', ['doubao/package.py'], { stdio: 'inherit' })
for (const name of ['跨境电商海外营销工作台', '跨境营销-' + version]) {
  await copyFile('doubao/merchant-workbench.zip', '交付/' + name + '.zip')
}
