window.OASamples = {
  props: ["refreshKey"],
  data() { return { rows: [], err: "", loading: false, filter: "" }; },
  computed: {
    filtered() {
      const q = this.filter.trim().toLowerCase();
      if (!q) return this.rows;
      return this.rows.filter((r) => JSON.stringify(r).toLowerCase().includes(q));
    },
    driftCount() {
      // 封条时刻漂移：正式态 sealed 却缺 sealed_at（缺陷「封样封条漏时刻埋雷」）
      return this.rows.filter((r) => r.status === "sealed" && r.sealed_at == null).length;
    }
  },
  watch: { refreshKey() { this.load(); } },
  async mounted() { await this.load(); },
  methods: {
    async load() {
      this.loading = true;
      try { this.rows = await OAApi.samples(); this.err = ""; }
      catch (e) { this.err = e.message; }
      finally { this.loading = false; }
    },
    fmtTs(ts) { if (!ts) return "—"; return new Date(ts * 1000).toLocaleString("zh-CN"); },
    isDrift(row) { return row.status === "sealed" && row.sealed_at == null; },
    rowClass(row) {
      // BUGFIX-01：无戳封样强制红灯，禁止借 sealed 状态色凑绿
      if (this.isDrift(row)) return "row-bad";
      const s = row.status;
      if (s === "sealed" || s === "locked" || s === "posted" || s === "released") return "row-ok";
      if (s === "draft" || s === "open" || s === "running") return "row-warn";
      if (s === "rejected" || s === "voided") return "row-bad";
      return "";
    }
  },
  template: `
  <div class="view-samples">
    <div class="view-head">
      <h2 class="section-title">封样台账</h2>
      <input class="filter-input" v-model="filter" placeholder="筛选关键字…" />
    </div>
    <div class="msg err" v-if="err">{{ err }}</div>
    <div class="anomaly-banner" v-if="driftCount > 0">
      <span class="badge anomaly">封样封条漏时刻埋雷</span>
      检测到 {{ driftCount }} 笔封样正式态缺 sealed_at，已挂异常服务，不计入已封齐套。
    </div>
    <p class="hint" v-if="loading">加载中…</p>
    <div class="table-wrap" v-else>
      <table class="data-table">
        <thead><tr><th>code</th><th>lot_code</th><th>status</th><th>weight_kg</th><th>sealed_at</th><th>对账</th></tr></thead>
        <tbody>
          <tr v-for="row in filtered" :key="row.id" :class="rowClass(row)">
            <td>{{ row.code }}</td><td>{{ row.lot_code }}</td><td>{{ row.status }}</td><td>{{ row.weight_kg }}</td>
            <td>{{ fmtTs(row.sealed_at) }}</td>
            <td>
              <span v-if="isDrift(row)" class="badge anomaly">无戳·账实漂移</span>
              <span v-else-if="row.status === 'sealed'" class="badge ok">时刻同窗</span>
              <span v-else class="muted">—</span>
            </td>
          </tr>
        </tbody>
      </table>
      <p class="foot" v-if="!filtered.length">暂无记录。</p>
      <p class="foot">共 {{ filtered.length }} 条 · 漂移 {{ driftCount }} 笔 · 接口 /api/samples · 异常 /api/anomalies/seal-timestamp</p>
    </div>
    <section class="panel help">
      <h3>业务提示</h3>
      <p>矿批取样后须先封样冻结，才能出具正式品位证并回写交割吨位。</p>
      <p>封样正式态必须带 sealed_at 封条时刻；缺时刻整笔拒写回滚，状态与时刻双写同窗。</p>
      <p>扣湿锁定后方可交割；交割回写后方可发运放行。</p>
    </section>
  </div>`
};
