<script lang="ts">
  import { onMount } from "svelte";

  let versions = $state<{ aogs: string | null; alasio: string }>();

  onMount(() => {
    void fetch("/aogs_ui/version.json")
      .then((response) => (response.ok ? response.json() : undefined))
      .then((data) => { versions = data; })
      .catch(() => {});
  });
</script>

{#if versions}
  <div class="versions">
    {#if versions.aogs}<span>Aogs v{versions.aogs}</span>{/if}
    <span>Alasio v{versions.alasio}</span>
  </div>
{/if}

<style>
  .versions {
    display: flex;
    flex-shrink: 0;
    flex-direction: column;
    line-height: 1.25;
    font-size: 0.6875rem;
    color: var(--muted-foreground);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
</style>
