const { createRequire } = require('node:module')
const path = require('node:path')
const fromFrontend = createRequire(path.resolve(__dirname, '../../../app/frontend/package.json'))

module.exports = {
  plugins: [fromFrontend('@tailwindcss/postcss')],
}
