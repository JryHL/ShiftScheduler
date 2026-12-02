<script setup>
import { useRouter } from 'vue-router'
const router = useRouter()

const props = defineProps({
    linkLocation: String,
    iconStyleName: String
})

const navigate = () => {
    router.push(props.linkLocation)
}
</script>


<template>
    <button class="img-button" @click="navigate">
        <i :class="props.iconStyleName" class="big-icon"></i>
<!-- Location for text -->
        <div class="button-text">
            <slot></slot>
        </div>
    </button>
</template>

<style scoped>
    .img-button {
        width: 150px;
        height: 200px;
        display: flex;
        flex-direction: column;
        justify-content: space-evenly;
    }
    .big-icon {
        font-size: 50px;
    }
    .button-text {
        font-size: 20px;
    }
</style>
