import React, { useState, useEffect } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import './Login.css';
import auth from '../../Services/auth';

const Login = () => {
  const location = useLocation();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [regName, setRegName] = useState('');
  const [regEmail, setRegEmail] = useState('');
  const [regPassword, setRegPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState('');
  const [successMessage, setSuccessMessage] = useState('');
  const [isSignUpMode, setIsSignUpMode] = useState(
    new URLSearchParams(location.search).get('signup') === 'true'
  );
  const [isLoading, setIsLoading] = useState(false);
  const [rememberMe, setRememberMe] = useState(false);
  const navigate = useNavigate();
  
  // Redirect if already logged in
  useEffect(() => {
    if (auth.isLoggedIn()) {
      navigate('/profile');
    }
    
    // Force a refresh of the Header component when this component mounts
    window.dispatchEvent(new Event('authChange'));
  }, [navigate]);

  // In handleLoginSubmit
  const handleLoginSubmit = async (e) => {
    e.preventDefault();
    
    // Basic validation
    if (!email || !password) {
      setError('Please fill in all fields');
      return;
    }
    
    setIsLoading(true);
    setError('');
    
    try {
      
      // Use the auth service's Login function
      const response = await auth.login(email, password);
      
      if (response.success) {
        
        // If remember me is checked, store email in localStorage
        if (rememberMe) {
          localStorage.setItem('rememberedEmail', email);
        } else {
          localStorage.removeItem('rememberedEmail');
        }

        window.dispatchEvent(new Event('authChange'));
        
        // Redirect to home page after successful login
        navigate('/profile');
      } else {
        // Handle unsuccessful login
        setError(response.message || 'Invalid email or password');
      }
    } catch (err) {
      console.error('Login failed:', err);
      setError('An unexpected error occurred. Please try again.');
    } finally {
      setIsLoading(false);
    }
  };

  // In handleRegisterSubmit
  const handleRegisterSubmit = async (e) => {
    e.preventDefault();
    
    // Basic validation
    if (!regName || !regEmail || !regPassword || !confirmPassword) {
      setError('Please fill in all fields');
      return;
    }

    if (regPassword !== confirmPassword) {
      setError('Passwords do not match');
      return;
    }

    if (regPassword.length < 8) {
      setError('Password must be at least 8 characters long');
      return;
    }
    
    setIsLoading(true);
    setError('');
    
    try {
      
      // Create userData object as expected by the auth.register function
      const userData = {
        name: regName,
        email: regEmail,
        password: regPassword,
        confirmPassword: confirmPassword
      };
      
      // Pass the userData object to register
      const response = await auth.register(userData);
      
      if (response.success) {
        setSuccessMessage('Registration successful! Logging you in...');
        
        // The enhanced register function should handle auto-login
        // Just need to dispatch auth change event and redirect
        window.dispatchEvent(new Event('authChange'));
        
        // Redirect to home page after successful registration
        setTimeout(() => navigate('/profile'), 500);
      } else {
        // Handle unsuccessful registration
        setError(response.message || 'Registration failed. Please try again.');
      }
    } catch (err) {
      console.error('Registration failed:', err);
      setError(err.message || 'Registration failed. Please try again.');
    } finally {
      setIsLoading(false);
    }
  };

  const toggleMode = () => {
    setIsSignUpMode(!isSignUpMode);
    setError('');
  };

  // Demo platform: one-click login as each seeded demo role.
  const demoAccounts = [
    { label: 'Admin', email: 'admin@example.com', password: 'admin123' },
    { label: 'Manager', email: 'ms@example.com', password: 'password123' },
    { label: 'Engineer L1', email: 'l1ms@example.com', password: 'password123' },
    { label: 'Engineer L2', email: 'l2ms@example.com', password: 'password123' },
    { label: 'Engineer L3', email: 'l3ms@example.com', password: 'password123' },
    { label: 'Customer', email: 'cus@example.com', password: 'password123' },
  ];

  const handleDemoLogin = async (account) => {
    setIsLoading(true);
    setError('');
    try {
      const response = await auth.login(account.email, account.password);
      if (response.success) {
        window.dispatchEvent(new Event('authChange'));
        navigate('/profile');
      } else {
        setError(response.message || `Demo login failed for ${account.label}`);
      }
    } catch (err) {
      console.error('Demo login failed:', err);
      setError('Demo login failed. Please try again.');
    } finally {
      setIsLoading(false);
    }
  };

  const handleSocialLogin = (provider) => {
    // Implementation would go here
    console.log(`Social login with ${provider} not implemented yet`);
  };

  useEffect(() => {
    const rememberedEmail = localStorage.getItem('rememberedEmail');
    if (rememberedEmail) {
      setEmail(rememberedEmail);
      setRememberMe(true);
    }
  }, []);

  return (
    <div className="login-page">
      <div className={`login-container ${isSignUpMode ? 'sign-up-mode' : ''}`}>
        <div className="forms-container">
          <div className="signin-signup">
            <form className="sign-in-form" onSubmit={handleLoginSubmit}>
              <h2 className="title">Sign in</h2>
              {error && <div className="error-message">{error}</div>}
              {successMessage && <div className="success-message">{successMessage}</div>}
              <div className="input-field">
                <i className="fas fa-user"></i>
                <input 
                  type="email" 
                  placeholder="Email" 
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required 
                />
              </div>
              <div className="input-field">
                <i className="fas fa-lock"></i>
                <input 
                  type="password" 
                  placeholder="Password" 
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required 
                />
              </div>
              <div className="form-options">
                <div className="remember-me">
                  <input 
                    type="checkbox" 
                    id="remember" 
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                  />
                  <label htmlFor="remember">Remember me</label>
                </div>
                <Link to="/forgot-password" className="forgot-password">Forgot password?</Link>
              </div>
              <button type="submit" className="login-btn solid" disabled={isLoading}>
                {isLoading ? 'Logging in...' : 'Login'}
              </button>

              <div className="demo-login">
                <p className="social-text">Demo platform — try a role:</p>
                <div className="demo-buttons">
                  {demoAccounts.map((account) => (
                    <button
                      key={account.label}
                      type="button"
                      className="demo-login-btn"
                      disabled={isLoading}
                      onClick={() => handleDemoLogin(account)}
                    >
                      {account.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="social-login">
                <p className="social-text">Or sign in with</p>
                <div className="social-media">
                  <button 
                    type="button" 
                    className="social-icon google"
                    onClick={() => handleSocialLogin('Google')}
                  >
                    <i className="fab fa-google"></i>
                  </button>
                  <button 
                    type="button" 
                    className="social-icon facebook"
                    onClick={() => handleSocialLogin('Facebook')}
                  >
                    <i className="fab fa-facebook-f"></i>
                  </button>
                  <button 
                    type="button" 
                    className="social-icon apple"
                    onClick={() => handleSocialLogin('Apple')}
                  >
                    <i className="fab fa-apple"></i>
                  </button>
                </div>
              </div>
            </form>
  
            <form className="sign-up-form" onSubmit={handleRegisterSubmit}>
              <h2 className="title">Sign up</h2>
              {error && <div className="error-message">{error}</div>}
              {successMessage && <div className="success-message">{successMessage}</div>}
              <div className="input-field">
                <i className="fas fa-user"></i>
                <input 
                  type="text" 
                  placeholder="Full Name" 
                  value={regName}
                  onChange={(e) => setRegName(e.target.value)}
                  required 
                />
              </div>
              <div className="input-field">
                <i className="fas fa-envelope"></i>
                <input 
                  type="email" 
                  placeholder="Email" 
                  value={regEmail}
                  onChange={(e) => setRegEmail(e.target.value)}
                  required 
                />
              </div>
              <div className="input-field">
                <i className="fas fa-lock"></i>
                <input 
                  type="password" 
                  placeholder="Password" 
                  value={regPassword}
                  onChange={(e) => setRegPassword(e.target.value)}
                  required 
                />
              </div>
              <div className="input-field">
                <i className="fas fa-lock"></i>
                <input 
                  type="password" 
                  placeholder="Confirm Password" 
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  required 
                />
              </div>
              <div className="password-requirements">
                <small>Password must be at least 8 characters long</small>
              </div>
              <button type="submit" className="login-btn solid" disabled={isLoading}>
                {isLoading ? 'Signing up...' : 'Sign up'}
              </button>
  
              {/* <div className="social-login">
                <p className="social-text">Or sign up with</p>
                <div className="social-media">
                  <button 
                    type="button" 
                    className="social-icon google"
                    onClick={() => handleSocialLogin('Google')}
                  >
                    <i className="fab fa-google"></i>
                  </button>
                  <button 
                    type="button" 
                    className="social-icon facebook"
                    onClick={() => handleSocialLogin('Facebook')}
                  >
                    <i className="fab fa-facebook-f"></i>
                  </button>
                  <button 
                    type="button" 
                    className="social-icon apple"
                    onClick={() => handleSocialLogin('Apple')}
                  >
                    <i className="fab fa-apple"></i>
                  </button>
                </div>
              </div> */}
            </form>
          </div>
        </div>
  
        <div className="panels-container">
          <div className="panel left-panel">
            <div className="content">
              <h3>New here?</h3>
              <p>Create an account and start your journey with us today!</p>
              <button className="login-btn transparent" onClick={toggleMode} id="sign-up-btn">Sign up</button>
            </div>
          </div>
  
          <div className="panel right-panel">
            <div className="content">
              <h3>One of us?</h3>
              <p>Sign in to access your account and continue your experience.</p>
              <button className="login-btn transparent" onClick={toggleMode} id="sign-in-btn">Sign in</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default Login;
