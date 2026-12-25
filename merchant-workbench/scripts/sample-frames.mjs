// Regenerate only when replacing the 6-second sample. The regular build reads
// the committed WebP, so end users and CI builds do not need system FFmpeg.
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import sharp from 'sharp'

const source = new URL('../public/renders/sample-silent.mp4', import.meta.url)
const dest = new URL('../public/renders/sample-frames.webp', import.meta.url)
const raster = execFileSync(
  process.env.FFMPEG_PATH || 'ffmpeg',
  [
    '-v',
    'error',
    '-i',
    fileURLToPath(source),
    '-vf',
    'fps=8,scale=144:256:flags=lanczos,tile=6x8',
    '-frames:v',
    '1',
    '-f',
    'image2pipe',
    '-c:v',
    'png',
    'pipe:1',
  ],
  { maxBuffer: 12 * 1024 * 1024 },
)
await sharp(raster).webp({ quality: 52, effort: 6 }).toFile(fileURLToPath(dest))
