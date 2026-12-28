<script lang="ts">
  import { getContext } from "svelte";
  import Gamepad2 from "@lucide/svelte/icons/gamepad-2";
  import { type I18nTextData, i18nTextToOneLine } from "$lib/components/arg/utils.svelte";
  import { ScrollArea } from "$lib/components/ui/scroll-area";
  import { t } from "$lib/i18n";
  import { useTopic } from "$lib/ws";
  import GameIcon from "./GameIcon.svelte";

  let { class: className }: { class?: string } = $props();
  const openCard = getContext<(nav: string, card: string) => void>("aogs.openCard");
  type Nav = Record<string, Record<string, { i18n?: I18nTextData }>>;
  const nav = useTopic<Nav>("ConfigNav");
  const games = $derived(
    Object.entries(nav.data ?? {}).flatMap(([key, cards]) => {
      const first = Object.keys(cards).find((card) => card !== "_info");
      if (key === "alas" || !first) return [];
      return [{ key, first, title: i18nTextToOneLine(cards._info?.i18n) || key }];
    }),
  );
</script>

<section class="aogs-games neushadow {className ?? ''}">
  <h2 class="aogs-panel-title"><Gamepad2 size={19} />{t.Aogs.Games()}</h2>
  <ScrollArea class="min-h-0 flex-1">
    <div class="aogs-tiles">
      {#each games as game (game.key)}
        <button type="button" title={game.title} onclick={() => openCard(game.key, game.first)}>
          <GameIcon name={game.key} />
          <span>{game.title}</span>
        </button>
      {:else}
        <span class="text-sm text-muted-foreground">{t.Overview.NavEmpty()}</span>
      {/each}
    </div>
  </ScrollArea>
</section>
