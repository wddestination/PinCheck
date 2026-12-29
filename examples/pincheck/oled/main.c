/* Offline source excerpt. Exercise both lines without driving a real display. */
#ifdef MATCH
#define SCL_PIN GPIO_Pin_6
#define SDA_PIN GPIO_Pin_7
#elif defined(WRONG)
#define SCL_PIN GPIO_Pin_7
#define SDA_PIN GPIO_Pin_6
#endif

void exercise_lines(void)
{
    GPIO_InitTypeDef pin;
    pin.GPIO_Pin = SCL_PIN | SDA_PIN;
    pin.GPIO_Mode = GPIO_Mode_Out_OD;
    pin.GPIO_Speed = GPIO_Speed_2MHz;
    GPIO_Init(GPIOB, &pin);
    GPIO_ResetBits(GPIOB, SCL_PIN);
    GPIO_ResetBits(GPIOB, SDA_PIN);
    GPIO_SetBits(GPIOB, SCL_PIN);
    GPIO_SetBits(GPIOB, SDA_PIN);
}
