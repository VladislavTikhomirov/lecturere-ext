document.addEventListener('DOMContentLoaded', () => {
    // Scroll-triggered animations for the home page
    if (document.querySelector('#info')) {
        gsap.registerPlugin(ScrollTrigger);

        gsap.utils.toArray('section').forEach((section, i) => {
            gsap.from(section, {
                scrollTrigger: {
                    trigger: section,
                    start: 'top 80%',
                    end: 'bottom 20%',
                    toggleActions: 'play none none reverse'
                },
                opacity: 0,
                y: 50,
                duration: 1
            });
        });
    }

    // --- DOM Elements ---
    const loginButton = document.getElementById('login-button');
    const registerButton = document.getElementById('register-button');
    const accountLink = document.getElementById('account-link');
    const logoutButton = document.getElementById('logout-button');
    const goToChatLink = document.getElementById('go-to-chat-link');
    const updateNameForm = document.getElementById('update-name-form');
    const updateEmailForm = document.getElementById('update-email-form');
    const updatePasswordForm = document.getElementById('update-password-form');
    const changeEmailFormDiv = document.getElementById('change-email-form');

    // --- UI Update Function ---
    function updateUI() {
        const token = localStorage.getItem('token');
        if (token) {
            if(loginButton) loginButton.style.display = 'none';
            if(registerButton) registerButton.style.display = 'none';
            if(accountLink) accountLink.style.display = 'inline';
            if(logoutButton) logoutButton.style.display = 'inline';
            if(goToChatLink) goToChatLink.style.display = 'inline';
        } else {
            if(loginButton) loginButton.style.display = 'inline';
            if(registerButton) registerButton.style.display = 'inline';
            if(accountLink) accountLink.style.display = 'none';
            if(logoutButton) logoutButton.style.display = 'none';
            if(goToChatLink) goToChatLink.style.display = 'none';
        }
    }

    // --- Event Listeners ---
    if (logoutButton) {
        logoutButton.addEventListener('click', () => {
            localStorage.removeItem('token');
            updateUI();
            if(window.location.pathname.includes('account') || window.location.pathname.includes('subjects')) {
                window.location.href = '/';
            }
        });
    }

    // --- Account Management Forms ---
    if (updateNameForm) {
        updateNameForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const formData = new FormData(updateNameForm);
            const data = Object.fromEntries(formData.entries());

            const response = await fetch('/account/name', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${localStorage.getItem('token')}`
                },
                body: JSON.stringify(data)
            });

            if (response.ok) {
                alert('Name updated successfully!');
            } else {
                const error = await response.json();
                alert(error.error);
            }
        });
    }

    if (updateEmailForm) {
        updateEmailForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const formData = new FormData(updateEmailForm);
            const data = Object.fromEntries(formData.entries());

            const response = await fetch('/account/email', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${localStorage.getItem('token')}`
                },
                body: JSON.stringify(data)
            });

            if (response.ok) {
                alert('Verification code sent to your new email.');
                // Create verification form
                const verificationForm = `
                    <div id="verify-email-form">
                        <h3>Verify New Email</h3>
                        <form id="verify-new-email-form">
                            <input type="text" name="otp" placeholder="Verification Code" required>
                            <button type="submit">Verify</button>
                        </form>
                    </div>
                `;
                changeEmailFormDiv.innerHTML += verificationForm;

                const verifyNewEmailForm = document.getElementById('verify-new-email-form');
                verifyNewEmailForm.addEventListener('submit', async (e) => {
                    e.preventDefault();
                    const formData = new FormData(verifyNewEmailForm);
                    const data = Object.fromEntries(formData.entries());

                    const response = await fetch('/account/email/verify', {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                            'Authorization': `Bearer ${localStorage.getItem('token')}`
                        },
                        body: JSON.stringify(data)
                    });

                    if (response.ok) {
                        alert('Email updated successfully!');
                        document.getElementById('verify-email-form').remove();
                    } else {
                        const error = await response.json();
                        alert(error.error);
                    }
                });


            } else {
                const error = await response.json();
                alert(error.error);
            }
        });
    }

    if (updatePasswordForm) {
        updatePasswordForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const formData = new FormData(updatePasswordForm);
            const data = Object.fromEntries(formData.entries());

            const response = await fetch('/account/password', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${localStorage.getItem('token')}`
                },
                body: JSON.stringify(data)
            });

            if (response.ok) {
                alert('Password updated successfully!');
                updatePasswordForm.reset();
            } else {
                const error = await response.json();
                alert(error.error);
            }
        });
    }


    // --- Initial UI Update ---
    updateUI();


    // --- Password Strength Validation ---
    function checkPasswordStrength(password) {
        const errors = [];
        if (password.length < 8) {
            errors.push("at least 8 characters");
        }
        if (!/\d/.test(password)) {
            errors.push("a number");
        }
        if (!/[!@#$%^&*(),.?":{}|<>]/.test(password)) {
            errors.push("a special character");
        }
        return errors;
    }

    function validatePasswordInput(passwordInput, errorDiv, submitButton, termsCheckbox = null) {
        const password = passwordInput.value;
        const errors = checkPasswordStrength(password);
        const termsChecked = termsCheckbox ? termsCheckbox.checked : true;

        if (errors.length > 0) {
            errorDiv.textContent = "Password must contain " + errors.join(', ');
            submitButton.disabled = true;
        } else {
            errorDiv.textContent = "";
            if (termsChecked) {
                submitButton.disabled = false;
            } else {
                submitButton.disabled = true;
            }
        }
    }

    // --- Event Listeners for Password Fields ---
    const registerPassword = document.getElementById('password');
    const termsCheckbox = document.getElementById('terms');
    if (registerPassword) {
        const errorDiv = document.getElementById('password-strength-error');
        const submitButton = document.querySelector('#register-form button[type="submit"]');
        submitButton.disabled = true;
        registerPassword.addEventListener('input', () => validatePasswordInput(registerPassword, errorDiv, submitButton, termsCheckbox));
        if (termsCheckbox) {
            termsCheckbox.addEventListener('input', () => validatePasswordInput(registerPassword, errorDiv, submitButton, termsCheckbox));
        }
    }

    const newPassword = document.getElementById('new-password');
    if (newPassword) {
        const errorDiv = document.querySelector('#reset-password-view #password-strength-error');
        const submitButton = document.querySelector('#reset-password-form button[type="submit"]');
        submitButton.disabled = true;
        newPassword.addEventListener('input', () => validatePasswordInput(newPassword, errorDiv, submitButton));
    }

    // --- OTP Input Handling ---
    function setupOtpInputs(container) {
        const inputs = container.querySelectorAll('.otp-input');
        inputs.forEach((input, index) => {
            input.addEventListener('input', () => {
                if (input.value.length === 1 && index < inputs.length - 1) {
                    inputs[index + 1].focus();
                }
            });

            input.addEventListener('keydown', (e) => {
                if (e.key === 'Backspace' && input.value.length === 0 && index > 0) {
                    inputs[index - 1].focus();
                }
            });

            input.addEventListener('paste', (e) => {
                e.preventDefault();
                const paste = (e.clipboardData || window.clipboardData).getData('text');
                const pasteDigits = paste.split('');
                inputs.forEach((input, i) => {
                    if (pasteDigits[i]) {
                        input.value = pasteDigits[i];
                        if (i < inputs.length - 1) {
                            inputs[i + 1].focus();
                        }
                    }
                });
            });
        });
    }

    const verifyOtpContainer = document.querySelector('#verify-form .otp-input-container');
    if (verifyOtpContainer) {
        setupOtpInputs(verifyOtpContainer);
    }

    const resetOtpContainer = document.querySelector('#reset-password-form .otp-input-container');
    if (resetOtpContainer) {
        setupOtpInputs(resetOtpContainer);
    }

    function getOtpValue(container) {
        const inputs = container.querySelectorAll('.otp-input');
        return Array.from(inputs).map(input => input.value).join('');
    }

    // Registration form submission
    const registerForm = document.querySelector('#register-form');
    if (registerForm) {
        registerForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const formData = new FormData(registerForm);
            const data = Object.fromEntries(formData.entries());

            const response = await fetch('/register', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify(data)
            });

            if (response.ok) {
                // Switch to verification view
                document.getElementById('register').style.display = 'none';
                document.getElementById('verify').style.display = 'block';
                startCountdown();
            } else {
                const error = await response.json();
                alert(error.error);
            }
        });
    }
    
    // Verification form submission
    const verifyForm = document.querySelector('#verify-form');
    if (verifyForm) {
        verifyForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const email = document.getElementById('email').value;
            const otp = getOtpValue(verifyOtpContainer);
            
            const response = await fetch('/verify', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ email, otp })
            });

            if (response.ok) {
                const { token } = await response.json();
                localStorage.setItem('token', token);
                alert('Verification successful! You are now logged in.');
                window.location.href = '/subjects';
            } else {
                const error = await response.json();
                alert(error.error);
            }
        });
    }

    // Forgot password form submission
    const forgotPasswordForm = document.querySelector('#forgot-password-form');
    if (forgotPasswordForm) {
        forgotPasswordForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const formData = new FormData(forgotPasswordForm);
            const data = Object.fromEntries(formData.entries());

            const response = await fetch('/forgot-password', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify(data)
            });

            if (response.ok) {
                document.getElementById('forgot-password-view').style.display = 'none';
                document.getElementById('reset-password-view').style.display = 'block';
            } else {
                const error = await response.json();
                alert(error.error);
            }
        });
    }

    // Reset password form submission
    const resetPasswordForm = document.querySelector('#reset-password-form');
    if (resetPasswordForm) {
        resetPasswordForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const email = document.querySelector('#forgot-password-view #email').value;
            const otp = getOtpValue(resetOtpContainer);
            const newPasswordValue = document.querySelector('#reset-password-view #new-password').value;
            
            const response = await fetch('/reset-password', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ email, otp, 'new-password': newPasswordValue })
            });

            if (response.ok) {
                alert('Password reset successful! You can now log in with your new password.');
                window.location.href = '/';
            } else {
                const error = await response.json();
                alert(error.error);
            }
        });
    }

    // Resend code
    const resendCodeLink = document.getElementById('resendCode');
    if (resendCodeLink) {
        resendCodeLink.addEventListener('click', (e) => {
            e.preventDefault();
            // TODO: Add logic to resend code
            startCountdown();
        });
    }

    // Countdown timer
    const countdownEl = document.getElementById('countdown');
    let countdown;
    function startCountdown() {
        resendCodeLink.style.display = 'none';
        countdownEl.style.display = 'inline';
        let timeLeft = 30;
        countdownEl.textContent = `Resend in ${timeLeft}s`;

        countdown = setInterval(() => {
            timeLeft--;
            countdownEl.textContent = `Resend in ${timeLeft}s`;
            if (timeLeft <= 0) {
                clearInterval(countdown);
                countdownEl.style.display = 'none';
                resendCodeLink.style.display = 'inline';
            }
        }, 1000);
    }
});
