/* Offline source excerpt. Missing intentionally leaves LED_PIN undefined. */
#ifdef MATCH
#define LED_PIN GPIO_Pin_0
#elif defined(WRONG)
#define LED_PIN GPIO_Pin_1
#endif

void led_on(void)
{
    GPIO_InitTypeDef pin;
    pin.GPIO_Pin = LED_PIN;
    pin.GPIO_Mode = GPIO_Mode_Out_PP;
    pin.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(GPIOA, &pin);
    GPIO_WriteBit(GPIOA, LED_PIN, Bit_SET);
}
