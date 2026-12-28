import unittest

from src.commands.other import pipixel


class PipixelTest(unittest.TestCase):
    def test_pipixel(self):
        self.assertEqual('Друг, вот такое, объективно???', pipixel('вот такое???', 'Друг'))
        self.assertEqual('Друг, вот такое, объективно', pipixel('вот такое', 'Друг'))
        self.assertEqual('Друг, вот такое, объективно..', pipixel('вот такое..', 'Друг'))

        self.assertEqual(
            'Чувак, чтобы тебя опиздюлить даже стараться не надо, объективно',
            pipixel('чтобы тебя опиздюлить даже стараться не надо', 'Чувак')
        )

        self.assertEqual(
            'Чувак, еще одно доказательство, что у пипикселя есть дочь, объективно',
            pipixel('еще одно доказательство, что у пипикселя есть дочь,', 'Чувак')
        )
        self.assertEqual(
            'Чувак, ух блядь, уже и масленица прошла, а блины всё никак не прекратятся, объективно',
            pipixel('Ух блядь, уже и масленица прошла, а блины всё никак не прекратятся', 'Чувак')
        )
        self.assertEqual(
            'Друг, короче, рапчур чаты отнимают слишком много времени, друзья, объективно.',
            pipixel('Короче, рапчур чаты отнимают слишком много времени, друзья.', 'Друг')
        )

        self.assertEqual('Чувак, конечно дорого, объективно.', pipixel('Конечно дорого.', 'Чувак'))
        self.assertEqual('Чувак, КОНЕЧНО дорого, объективно.', pipixel('КОНЕЧНО дорого.', 'Чувак'))

    def test_closing_quotes(self):
        for quoted in ('"раз два три"', "'раз два три'", '«раз два три»', '“раз два три”', '‘раз два три’'):
            with self.subTest(quoted=quoted):
                self.assertEqual('Друг, ' + quoted + ', объективно', pipixel(quoted, 'Друг'))

        self.assertEqual('Друг, ответ «да?», объективно!', pipixel('Ответ «да?»!', 'Друг'))
        self.assertEqual('Друг, «да» и нет, объективно.', pipixel('«да» и нет.', 'Друг'))

    def test_objective(self):
        self.assertEqual('Объективно?', pipixel('Чувак ты в курсе что Васильев дурак...', ''))
        self.assertEqual('Объективно?', pipixel('Чувак ты в курсе что Васильев дурак', ''))

    def test_puk(self):
        self.assertEqual('>пук', pipixel('Объективно?', ''))
        self.assertEqual('>пук', pipixel('>объективно', ''))

    def test_objective_bracket(self):
        self.assertEqual('>объективно', pipixel('пук', ''))
        self.assertEqual('>объективно', pipixel('>пук', ''))
        self.assertEqual('>объективно', pipixel('> норка', ''))
