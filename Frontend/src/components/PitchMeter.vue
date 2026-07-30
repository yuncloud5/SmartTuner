<template>
  <div class="pitch-meter">
    <div class="meter-container">
      <div class="meter-scale">
        <!-- 刻度线 -->
        <div 
          v-for="mark in scaleMarks" 
          :key="mark.value"
          class="scale-mark"
          :style="{ left: `${getMarkPosition(mark.value)}%` }"
        >
          <span class="mark-label">{{ mark.label }}</span>
        </div>
      </div>
      
      <!-- 指针 -->
      <div 
        class="needle"
        :style="{ 
          left: `${getNeedlePosition()}%`,
          backgroundColor: needleColor
        }"
      ></div>
      
      <!-- 中心标记 -->
      <div class="center-mark"></div>
    </div>
    
    <div class="cents-display">
      <span class="cents-value">{{ centsDisplay }}</span>
      <span class="cents-unit">cents</span>
    </div>
    
    <div class="status-indicator">
      <span :class="['status-text', statusClass]">{{ statusText }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useTunerStore } from '@/stores/tuner'

const tunerStore = useTunerStore()

// 刻度标记
const scaleMarks = [
  { value: -50, label: '-50' },
  { value: -25, label: '-25' },
  { value: 0, label: '0' },
  { value: 25, label: '25' },
  { value: 50, label: '50' }
]

// 计算刻度位置 (0% = -50, 100% = +50)
const getMarkPosition = (value: number): number => {
  return ((value + 50) / 100) * 100
}

// 计算指针位置
const getNeedlePosition = (): number => {
  if (tunerStore.isSilence) {
    return 50 // 中心位置
  }
  const clampedCents = Math.max(-50, Math.min(50, tunerStore.cents_error))
  return ((clampedCents + 50) / 100) * 100
}

// cents显示值
const centsDisplay = computed(() => {
  if (tunerStore.isSilence) {
    return '--'
  }
  return tunerStore.cents_error.toFixed(1)
})

// 指针颜色
const needleColor = computed(() => {
  if (tunerStore.isSilence) {
    return '#999'
  }
  if (tunerStore.signalState !== 'stable') {
    return '#FF9800'
  }
  const absCents = Math.abs(tunerStore.cents_error)
  if (absCents <= 5) {
    return '#4CAF50' // 绿色 - 准确
  } else if (absCents <= 15) {
    return '#FF9800' // 橙色 - 接近
  } else {
    return '#F44336' // 红色 - 偏差大
  }
})

// 状态文本
const statusText = computed(() => {
  if (tunerStore.isSilence) {
    return '静音'
  }
  if (tunerStore.signalState === 'unstable') {
    return '音高波动'
  }
  if (tunerStore.signalState === 'silence') {
    return '信号暂失'
  }
  switch (tunerStore.status) {
    case 'in_tune':
      return '准确'
    case 'sharp':
      return '偏高'
    case 'flat':
      return '偏低'
    default:
      return '--'
  }
})

// 状态文本颜色类
const statusClass = computed(() => {
  if (tunerStore.isSilence) {
    return 'silent'
  }
  if (tunerStore.signalState !== 'stable') {
    return 'unstable'
  }
  switch (tunerStore.status) {
    case 'in_tune':
      return 'in-tune'
    case 'sharp':
      return 'sharp'
    case 'flat':
      return 'flat'
    default:
      return ''
  }
})
</script>

<style scoped>
.pitch-meter {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
  padding: 20px;
}

.meter-container {
  position: relative;
  width: 300px;
  height: 60px;
  background: #f5f5f5;
  border-radius: 30px;
  overflow: hidden;
}

.meter-scale {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px;
}

.scale-mark {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  width: 2px;
  height: 20px;
  background: #666;
}

.mark-label {
  position: absolute;
  top: 25px;
  left: 50%;
  transform: translateX(-50%);
  font-size: 12px;
  color: #666;
}

.needle {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translateX(-50%) translateY(-50%);
  width: 4px;
  height: 40px;
  border-radius: 2px;
  transition: transform 0.1s ease-out, background-color 0.3s ease;
  z-index: 10;
}

.center-mark {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translateX(-50%) translateY(-50%);
  width: 3px;
  height: 30px;
  background: #333;
  z-index: 5;
}

.cents-display {
  display: flex;
  align-items: baseline;
  gap: 4px;
}

.cents-value {
  font-size: 28px;
  font-weight: bold;
  color: #333;
}

.cents-unit {
  font-size: 16px;
  color: #666;
}

.status-indicator {
  margin-top: 8px;
}

.status-text {
  font-size: 18px;
  font-weight: bold;
  padding: 4px 12px;
  border-radius: 12px;
}

.status-text.in-tune {
  color: #4CAF50;
  background: rgba(76, 175, 80, 0.1);
}

.status-text.sharp {
  color: #F44336;
  background: rgba(244, 67, 54, 0.1);
}

.status-text.flat {
  color: #2196F3;
  background: rgba(33, 150, 243, 0.1);
}

.status-text.silent {
  color: #999;
  background: rgba(153, 153, 153, 0.1);
}

.status-text.unstable {
  color: #B7791F;
  background: rgba(237, 137, 54, 0.12);
}
</style>
