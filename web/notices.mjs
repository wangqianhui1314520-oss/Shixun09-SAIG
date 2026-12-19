import { readFileSync, writeFileSync } from 'node:fs'

const notices = ['react','react-dom','scheduler','lucide-react','vite'].map(id => {
  const source = f => readFileSync(new URL('./node_modules/'+id+'/'+f, import.meta.url),'utf8')
  const { name, version } = JSON.parse(source('package.json'))
  const content = source(id==='vite'?'LICENSE.md':'LICENSE')
  return name+' '+version+'\n\n'+content.trim()
})
writeFileSync(new URL('./public/frontend-licenses.txt',import.meta.url),notices.join('\n\n-----\n\n')+'\n')
