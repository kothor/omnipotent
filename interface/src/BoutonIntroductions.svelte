<script>
  import { introductions, basculerIntroductions } from "./introductions.svelte.js";
</script>

<button type="button" onclick={basculerIntroductions}>{introductions.montrees ? "Cacher les introductions" : "Montrer les introductions"}</button>
