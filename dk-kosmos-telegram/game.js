// Telegram WebApp Init
const tg = window.Telegram.WebApp;
tg.ready();
tg.expand();
tg.setHeaderColor('#1a0b2e');
tg.setBackgroundColor('#1a0b2e');

// Game Config
const config = {
    type: Phaser.AUTO,
    width: 720,
    height: 1280,
    parent: 'game-container',
    backgroundColor: '#1a0b2e',
    pixelArt: true,
    physics: {
        default: 'arcade',
        arcade: {
            gravity: { y: 1200 },
            debug: false
        }
    },
    scene: {
        preload: preload,
        create: create,
        update: update
    },
    scale: {
        mode: Phaser.Scale.FIT,
        autoCenter: Phaser.Scale.CENTER_BOTH
    }
};

const game = new Phaser.Game(config);

let player;
let platforms;
let cursors;
let currentChar = 'anton';
let rescuedCount = 0;
let scoreText;
let swapBtn;

function preload() {
    // Создаем программную графику (пока нет спрайтов)
    const graphics = this.make.graphics({ x: 0, y: 0, add: false });
    
    // Антон (белый костюм)
    graphics.fillStyle(0xffffff, 1);
    graphics.fillRect(0, 0, 32, 48);
    graphics.fillStyle(0x00ffff, 1);
    graphics.fillRect(8, 8, 16, 8);
    graphics.generateTexture('anton', 32, 48);
    graphics.clear();
    
    // Юнис (синий костюм)
    graphics.fillStyle(0x0066cc, 1);
    graphics.fillRect(0, 0, 32, 48);
    graphics.fillStyle(0xff00ff, 1);
    graphics.fillRect(12, 16, 8, 20);
    graphics.generateTexture('yunis', 32, 48);
    graphics.clear();
    
    // Пантера
    graphics.fillStyle(0x000000, 1);
    graphics.fillRect(0, 16, 48, 24);
    graphics.fillStyle(0xff00ff, 1);
    graphics.fillCircle(8, 20, 3);
    graphics.fillCircle(16, 20, 3);
    graphics.generateTexture('panther', 48, 32);
    graphics.clear();
    
    // Платформа
    graphics.fillStyle(0x9900ff, 1);
    graphics.fillRect(0, 0, 200, 32);
    graphics.fillStyle(0x00ffff, 1);
    graphics.fillRect(0, 0, 200, 4);
    graphics.generateTexture('platform', 200, 32);
    graphics.clear();
    
    // Девушка
    graphics.fillStyle(0xff00ff, 1);
    graphics.fillRect(0, 0, 28, 44);
    graphics.fillStyle(0xffffff, 1);
    graphics.fillCircle(14, 10, 8);
    graphics.generateTexture('girl', 28, 44);
    graphics.clear();
    
    // Лазер
    graphics.fillStyle(0x00ffff, 1);
    graphics.fillRect(0, 0, 40, 6);
    graphics.generateTexture('laser', 40, 6);
    
    document.getElementById('loading').style.display = 'none';
}

function create() {
    // Фон (градиент)
    const bg = this.add.graphics();
    bg.fillGradientStyle(0x1a0b2e, 0x1a0b2e, 0x2d1b4e, 0x2d1b4e, 1);
    bg.fillRect(0, 0, 720, 1280);
    
    // Платформы
    platforms = this.physics.add.staticGroup();
    platforms.create(360, 1240, 'platform').setDisplaySize(720, 40).refreshBody();
    platforms.create(200, 950, 'platform').setDisplaySize(300, 32).refreshBody();
    platforms.create(520, 750, 'platform').setDisplaySize(300, 32).refreshBody();
    platforms.create(150, 550, 'platform').setDisplaySize(250, 32).refreshBody();
    platforms.create(570, 400, 'platform').setDisplaySize(250, 32).refreshBody();
    
    // Игрок
    player = this.physics.add.sprite(100, 1150, 'anton');
    player.setBounce(0.1);
    player.setCollideWorldBounds(true);
    player.setScale(2);
    
    // Коллизии
    this.physics.add.collider(player, platforms);
    
    // Девушки для спасения
    createRescuableTargets(this);
    
    // UI
    scoreText = this.add.text(20, 20, '💜 0/7', { 
        fontSize: '32px', 
        fill: '#ff00ff',
        fontFamily: 'Courier New',
        stroke: '#00ffff',
        strokeThickness: 4
    }).setScrollFactor(0).setDepth(100);
    
    // Кнопка смены персонажа
    swapBtn = this.add.text(620, 20, '🔄', { 
        fontSize: '40px',
        fontFamily: 'Courier New'
    })
    .setScrollFactor(0)
    .setDepth(100)
    .setInteractive({ useHandCursor: true })
    .on('pointerdown', () => swapCharacter(this));
    
    // Тач-управление
    createTouchControls(this);
    
    // Клавиатура
    cursors = this.input.keyboard.createCursorKeys();
    
    // Камера
    this.cameras.main.setBounds(0, 0, 720, 2000);
    this.physics.world.setBounds(0, 0, 720, 2000);
    this.cameras.main.startFollow(player, true, 0.1, 0.1);
}

function createRescuableTargets(scene) {
    const positions = [
        { x: 200, y: 900 },
        { x: 520, y: 700 },
        { x: 150, y: 500 },
        { x: 570, y: 350 },
        { x: 360, y: 200 },
        { x: 100, y: 100 },
        { x: 620, y: 50 }
    ];
    
    positions.forEach((pos, index) => {
        const girl = scene.physics.add.sprite(pos.x, pos.y, 'girl');
        girl.setScale(1.5);
        girl.setImmovable(true);
        girl.rescued = false;
        
        scene.physics.add.overlap(player, girl, () => {
            if (!girl.rescued) {
                girl.rescued = true;
                rescuedCount++;
                scoreText.setText('💜 ' + rescuedCount + '/7');
                
                // Эффект исчезновения
                scene.tweens.add({
                    targets: girl,
                    alpha: 0,
                    scale: 0,
                    duration: 500,
                    onComplete: () => girl.destroy()
                });
                
                // Вибрация в Telegram
                if (tg.HapticFeedback) {
                    tg.HapticFeedback.impactOccurred('light');
                }
            }
        });
    });
}

function createTouchControls(scene) {
    const btnStyle = { fontSize: '48px', color: '#ffffff', alpha: 0.5 };
    
    // Лево
    const leftZone = scene.add.zone(100, 1150, 120, 120).setInteractive();
    const leftText = scene.add.text(100, 1150, '◀', btnStyle).setOrigin(0.5);
    
    leftZone.on('pointerdown', () => { scene.leftPressed = true; });
    leftZone.on('pointerup', () => { scene.leftPressed = false; });
    leftZone.on('pointerout', () => { scene.leftPressed = false; });
    
    // Право
    const rightZone = scene.add.zone(250, 1150, 120, 120).setInteractive();
    const rightText = scene.add.text(250, 1150, '▶', btnStyle).setOrigin(0.5);
    
    rightZone.on('pointerdown', () => { scene.rightPressed = true; });
    rightZone.on('pointerup', () => { scene.rightPressed = false; });
    rightZone.on('pointerout', () => { scene.rightPressed = false; });
    
    // Прыжок
    const jumpZone = scene.add.zone(620, 1150, 100, 120).setInteractive();
    const jumpText = scene.add.text(620, 1150, '▲', btnStyle).setOrigin(0.5);
    
    jumpZone.on('pointerdown', () => { scene.jumpPressed = true; });
    jumpZone.on('pointerup', () => { scene.jumpPressed = false; });
    
    scene.leftPressed = false;
    scene.rightPressed = false;
    scene.jumpPressed = false;
}

function swapCharacter(scene) {
    if (!player) return;
    
    currentChar = currentChar === 'anton' ? 'yunis' : 'anton';
    player.setTexture(currentChar);
    
    // Эффект смены
    scene.tweens.add({
        targets: player,
        scaleX: 1.5,
        scaleY: 1.5,
        duration: 100,
        yoyo: true,
        onComplete: () => {
            player.setScale(2);
        }
    });
    
    if (tg.HapticFeedback) {
        tg.HapticFeedback.impactOccurred('medium');
    }
}

function update() {
    if (!player) return;
    
    const scene = this;
    
    // Движение (клавиатура + тач)
    if (cursors.left.isDown || scene.leftPressed) {
        player.setVelocityX(-250);
        player.setFlipX(true);
    } else if (cursors.right.isDown || scene.rightPressed) {
        player.setVelocityX(250);
        player.setFlipX(false);
    } else {
        player.setVelocityX(0);
    }
    
    // Прыжок
    if ((cursors.up.isDown || scene.jumpPressed) && player.body.touching.down) {
        player.setVelocityY(-550);
        
        if (tg.HapticFeedback) {
            tg.HapticFeedback.impactOccurred('light');
        }
    }
    
    // Проверка победы
    if (rescuedCount >= 7 && player.y < 150) {
        showVictory(scene);
    }
}

function showVictory(scene) {
    if (scene.victoryShown) return;
    scene.victoryShown = true;
    
    const overlay = scene.add.graphics();
    overlay.fillStyle(0x000000, 0.8);
    overlay.fillRect(0, 0, 720, 1280);
    
    const title = scene.add.text(360, 500, '🎵 КОНЦЕРТ НАЧАЛСЯ! 🎵', {
        fontSize: '36px',
        fill: '#ff00ff',
        fontFamily: 'Courier New',
        align: 'center',
        stroke: '#00ffff',
        strokeThickness: 6
    }).setOrigin(0.5);
    
    const subtitle = scene.add.text(360, 650, 'Спасено: ' + rescuedCount + '/7\nВсе девушки на сцене!', {
        fontSize: '24px',
        fill: '#ffffff',
        fontFamily: 'Courier New',
        align: 'center'
    }).setOrigin(0.5);
    
    tg.showPopup({
        title: '🎉 ПОБЕДА!',
        message: 'Ты спас всех девушек! Концерт DK KOSMOS состоялся!',
        buttons: [{ id: 'ok', type: 'ok', text: 'КРУТО!' }]
    });
}

// Обработка кнопок Telegram
tg.onEvent('popup_closed', (buttonId) => {
    if (buttonId === 'ok') {
        location.reload();
    }
});
