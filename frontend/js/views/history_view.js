window.OAHistory = {
  props: ["refreshKey"],
  data() { return { timeline: null, err: "", tab: "changes" }; },
  watch: { refreshKey() { this.load(); } },
  async mounted() { await this.load(); },
  methods: {
    async load() {
      try { this.timeline = await OAApi.timeline(); this.err = ""; }
      catch (e) { this.err = e.message; }
    },
    fmtTs(ts) { if (!ts) return "—"; return new Date(ts * 1000).toLocaleString("zh-CN"); }
  },
  computed: {
    driftRows() { return (this.timeline && this.timeline.seal_drift) || []; }
  },
  template: `
  <div class="view-history">
    <h2 class="section-title">变更与审计时间线</h2>
    <div class="msg err" v-if="err">{{ err }}</div>
    <div class="anomaly-banner" v-if="driftRows.length">
      <span class="badge anomaly">封样封条漏时刻埋雷</span>
      沿革巡检发现 {{ driftRows.length }} 笔 sealed 无 sealed_at，独立挂账，不并入已封齐套。
    </div>
    <div class="tabs" v-if="timeline">
      <button type="button" :class="{'active': tab==='changes'}" @click="tab='changes'">字段变更</button>
      <button type="button" :class="{'active': tab==='audits'}" @click="tab='audits'">审计动作</button>
      <button type="button" :class="{'active': tab==='drift'}" @click="tab='drift'">封条漂移 ({{ driftRows.length }})</button>
    </div>
    <table class="data-table" v-show="timeline && tab==='changes'">
      <thead><tr><th>实体</th><th>字段</th><th>旧值</th><th>新值</th><th>操作者</th><th>时间</th></tr></thead>
      <tbody>
        <tr v-for="row in (timeline && timeline.changes) || []" :key="'c'+row.id">
          <td>{{ row.entity_type }}/{{ row.entity_id }}</td>
          <td>{{ row.field_name }}</td>
          <td>{{ row.old_value }}</td>
          <td>{{ row.new_value }}</td>
          <td>{{ row.actor }}</td>
          <td>{{ fmtTs(row.created_at) }}</td>
        </tr>
      </tbody>
    </table>
    <table class="data-table" v-show="timeline && tab==='audits'">
      <thead><tr><th>操作者</th><th>动作</th><th>目标</th><th>说明</th><th>时间</th></tr></thead>
      <tbody>
        <tr v-for="row in (timeline && timeline.audits) || []" :key="'a'+row.id">
          <td>{{ row.actor }}</td>
          <td>{{ row.action }}</td>
          <td>{{ row.target }}</td>
          <td>{{ row.detail }}</td>
          <td>{{ fmtTs(row.created_at) }}</td>
        </tr>
      </tbody>
    </table>
    <table class="data-table" v-show="timeline && tab==='drift'">
      <thead><tr><th>sample_id</th><th>sample_code</th><th>lot_code</th><th>status</th><th>sealed_at</th><th>缺陷</th></tr></thead>
      <tbody>
        <tr v-for="row in driftRows" :key="'d'+row.sample_id" class="row-bad">
          <td>{{ row.sample_id }}</td>
          <td>{{ row.sample_code }}</td>
          <td>{{ row.lot_code }}</td>
          <td>{{ row.status }}</td>
          <td>—</td>
          <td><span class="badge anomaly">{{ row.defect }}</span></td>
        </tr>
      </tbody>
    </table>
  </div>`
};
