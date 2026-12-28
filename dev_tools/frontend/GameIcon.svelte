<script lang="ts">
  import LayoutDashboard from "@lucide/svelte/icons/layout-dashboard";
  import SlidersHorizontal from "@lucide/svelte/icons/sliders-horizontal";
  import Orbit from "@lucide/svelte/icons/orbit";
  import Sparkles from "@lucide/svelte/icons/sparkles";
  import Swords from "@lucide/svelte/icons/swords";
  import Crosshair from "@lucide/svelte/icons/crosshair";
  import Cat from "@lucide/svelte/icons/cat";
  import CloudFog from "@lucide/svelte/icons/cloud-fog";
  import Sword from "@lucide/svelte/icons/sword";
  import Eclipse from "@lucide/svelte/icons/eclipse";
  import TramFront from "@lucide/svelte/icons/tram-front";
  import Gamepad2 from "@lucide/svelte/icons/gamepad-2";

  let { name }: { name: string } = $props();
  const icons: Record<string, typeof Gamepad2> = {
    overview: LayoutDashboard, alas: SlidersHorizontal, promilia: Orbit,
    starsavior: Sparkles, browndust: Swords, crosscore: Crosshair,
    trickcal: Cat, hazeworld: CloudFog, lostsword: Sword, chaoszero: Eclipse, resonance: TramFront,
  };
  const Icon = $derived(icons[name] ?? Gamepad2);
</script>

<span class="aogs-icon" data-game={name} aria-hidden="true"><Icon size={18} strokeWidth={1.8} /></span>
