import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { routes } from './index'

describe('练习路由', () => {
  it('不再注册旧练习入口', () => {
    expect(routes.some((route) => route.path === '/practice')).toBe(false)
  })

  it('分别加载钢琴和吉他练习页面', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes })
    await router.push('/practice/piano')
    expect(router.currentRoute.value.name).toBe('PianoPractice')
    await router.push('/practice/guitar')
    expect(router.currentRoute.value.name).toBe('GuitarPractice')
  })

  it('兼容已有的钢琴练习路径', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes })
    await router.push('/practice/piano-practice')
    expect(router.currentRoute.value.name).toBe('PianoPractice')
  })
})
