interface Reply {
  id: number
  ok: boolean
  data?: unknown
  error?: string
  progress?: { done: number; total: number; name: string }
}
interface Bridge {
  postMessage: (message: object) => void
  addEventListener: (event: 'message', cb: (event: MessageEvent<Reply>) => void) => void
}
const bridge = (window as Window & { chrome?: { webview?: Bridge } }).chrome?.webview
const waiting = new Map<number, (reply: Reply) => void>()
let serial = 0
bridge?.addEventListener('message', ({ data }) => waiting.get(data.id)?.(data))

export function ask<T>(
  action: string,
  payload: object = {},
  progress?: (event: NonNullable<Reply['progress']>) => void,
): Promise<T> {
  return new Promise((resolve, reject) => {
    if (!bridge) return reject(new Error('请从解压目录启动 CamQuay.exe。'))
    const id = ++serial
    waiting.set(id, (reply) => {
      if (reply.progress) return progress?.(reply.progress)
      waiting.delete(id)
      if (reply.ok) resolve(reply.data as T)
      else reject(new Error(reply.error || '操作未完成'))
    })
    try {
      bridge.postMessage(JSON.parse(JSON.stringify({ id, action, payload })))
    } catch (e) {
      waiting.delete(id)
      reject(e)
    }
  })
}
