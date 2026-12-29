/* Offline source excerpt. Only the read operation changes between targets. */
#define KEY_INIT_PIN GPIO_Pin_0
#ifdef MATCH
#define KEY_READ_PIN GPIO_Pin_0
#elif defined(WRONG)
#define KEY_READ_PIN GPIO_Pin_1
#endif

int key_pressed(void)
{
    GPIO_InitTypeDef pin;
    pin.GPIO_Pin = KEY_INIT_PIN;
    pin.GPIO_Mode = GPIO_Mode_IPU;
    GPIO_Init(GPIOB, &pin);
    return GPIO_ReadInputDataBit(GPIOB, KEY_READ_PIN) == Bit_RESET;
}
