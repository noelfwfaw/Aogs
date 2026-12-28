<script lang="ts">
  import ListChecks from "@lucide/svelte/icons/list-checks";
  import Layers from "@lucide/svelte/icons/layers";
  import Clock3 from "@lucide/svelte/icons/clock-3";
  import type { TaskQueueData } from "$lib/components/scheduler";
  import { t } from "$lib/i18n";
  import { useTopic } from "$lib/ws";

  let { class: className }: { class?: string } = $props();
  const queue = useTopic<TaskQueueData>("TaskQueue");
  // Pending already includes the task being executed.
  const pending = $derived(queue.data?.pending?.length ?? 0);
  const waiting = $derived(queue.data?.waiting?.length ?? 0);
</script>

<dl data-slot="progress" class="neushadow aogs-stats {className ?? ''}">
  <div><dt><ListChecks />{t.Aogs.Tasks()}</dt><dd>{pending + waiting}</dd></div>
  <div><dt><Layers />{t.Aogs.Pending()}</dt><dd>{pending}</dd></div>
  <div><dt><Clock3 />{t.Aogs.Waiting()}</dt><dd>{waiting}</dd></div>
</dl>
