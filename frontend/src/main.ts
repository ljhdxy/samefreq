import { createApp } from 'vue'
import App from './App.vue'
import './styles/tokens.css'

const app = createApp(App)

// 单个组件渲染出错不该让整页白屏：留日志，其余部分继续可用
app.config.errorHandler = (err, _instance, info) => {
  console.error(`[vue] ${info}`, err)
}

app.mount('#app')
