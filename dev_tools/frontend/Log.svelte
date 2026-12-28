<script lang="ts">
  import Terminal from "@lucide/svelte/icons/terminal";
  import Search from "@lucide/svelte/icons/search";
  import { t } from "$lib/i18n";
  import { useTopic } from "$lib/ws";
  import LogDisplay from "./LogDisplay.svelte";
  import type { LogDataProps } from "./types";

  let { class: className }: { class?: string } = $props();
  const log = useTopic<LogDataProps[]>("Log");
  let query = $state("");
  const term = $derived(query.trim().toLowerCase());
  const entries = $derived(term
    ? log.data?.filter(({ l, m, e }) => [l, m, e].some((text) => text?.toLowerCase().includes(term)))
    : log.data);
</script>

<section class="aogs-log neushadow {className ?? ''}">
  <div class="aogs-log-bar">
    <h2 class="aogs-panel-title"><Terminal size={18} />{t.Aogs.Logs()}</h2>
    <label>
      <Search size={15} />
      <input type="search" bind:value={query} placeholder={t.Aogs.Search()} aria-label={t.Aogs.Search()} />
    </label>
  </div>
  {#if entries?.length}
    <div class="min-h-0 flex-1">
      <LogDisplay data={entries} />
    </div>
  {:else}
    <div class="aogs-log-empty">
      <svg width="116" height="88" viewBox="0 0 116 88" fill="none" aria-hidden="true">
        <ellipse cx="58" cy="75" rx="44" ry="4" fill="currentColor" opacity=".1"/>
        <g stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
          <rect x="26" y="17" width="68" height="49" rx="8" transform="rotate(9 60 42)" fill="currentColor" opacity=".14"/>
          <rect x="21" y="22" width="68" height="48" rx="8" fill="var(--card)"/>
          <path d="M21 35H89M33 45l6 5-6 5m11 0h10M99 12v10m-5-5h10M9 54v6m-3-3h6"/>
          <path d="M30 29h.1m5 0h.1m5 0h.1" stroke-width="3"/>
          <circle cx="15" cy="13" r="2"/><circle cx="102" cy="57" r="2.5"/>
        </g>
      </svg>
      {term ? t.Aogs.NoMatches() : t.Overview.LogEmpty()}
    </div>
  {/if}
</section>
