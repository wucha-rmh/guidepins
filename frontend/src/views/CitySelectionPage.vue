<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import CityPicker from '../components/CityPicker.vue'
import journeyIllustration from '../assets/illustrations/city-journey.svg'

const route = useRoute()
const personalMaps = computed(() => route.query.tab === 'mine')
</script>
<template>
  <div class="city-page">
    <section class="city-hero" aria-labelledby="city-heading">
      <div class="city-intro">
        <span class="eyebrow">城市漫游，从这里开始</span>
        <h1 id="city-heading">从一座城市，<br /><em>开始拾点</em></h1>
        <p>{{ personalMaps ? '选择一座城市，查看或创建自己的地图' : '选择城市，打开公共地图，查看沿途地点' }}</p>
        <!-- 步骤只说明已有的访客流程，不暗示路线规划或个人收藏功能。 -->
        <ol class="journey-steps" aria-label="探索方式"><li><span aria-hidden="true">1</span>选择城市</li><li><span aria-hidden="true">2</span>打开公共地图</li><li><span aria-hidden="true">3</span>查看地点</li></ol>
        <section class="city-directory" aria-labelledby="directory-heading">
          <h2 id="directory-heading" class="visually-hidden">{{ personalMaps ? '选择城市，查看我的地图' : '选择城市' }}</h2>
          <CityPicker />
        </section>
      </div>
      <!-- 手绘线稿仅作品牌装饰，不承担地理数据展示，也不请求底图资源。 -->
      <div class="journey-art" aria-hidden="true">
        <img :src="journeyIllustration" alt="" />
        <span class="art-compass">N<br /><span>↑</span></span>
      </div>
    </section>

    <footer class="page-footnote"><span>拾点地图<span class="footer-dot" aria-hidden="true">·</span>城市漫游手记</span><span>公共地图，自由浏览</span></footer>

  </div>
</template>
