package com.Elvis.ticket.service;

import com.Elvis.ticket.model.*;
import com.Elvis.ticket.repository.*;
import com.Elvis.ticket.security.JwtTokenProvider;
import com.Elvis.ticket.dto.RegisterRequest;
import com.Elvis.ticket.dto.UserResponseDTO;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.security.authentication.AuthenticationManager;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;

@Service
@RequiredArgsConstructor
@Slf4j
public class AuthService {
    private final AuthenticationManager authenticationManager;
    private final JwtTokenProvider jwtTokenProvider;
    private final UserRepository userRepository;
    private final PasswordEncoder passwordEncoder;
    private final CustomerRepository customerRepository;

    public String authenticate(String email, String password) {
        log.debug("Attempting to authenticate user with email: {}", email);
        try {
            Authentication authentication = authenticationManager.authenticate(
                new UsernamePasswordAuthenticationToken(email, password)
            );
            SecurityContextHolder.getContext().setAuthentication(authentication);
            return jwtTokenProvider.generateToken(authentication);
        } catch (Exception e) {
            log.error("Authentication failed for user: {}", email, e);
            throw new RuntimeException("Invalid credentials", e);
        }
    }

    @Transactional
    public UserResponseDTO register(RegisterRequest request) {
        log.debug("Registering new user with email: {}", request.getEmail());
        if (userRepository.existsByEmail(request.getEmail())) {
            throw new RuntimeException("Email already exists");
        }

        // Public registration always creates a CUSTOMER. The request DTO has
        // no id/role fields, so a client cannot self-assign a staff role or
        // overwrite an existing account. Staff accounts are created by an
        // admin through /api/users (ROLE_ADMIN only).
        User user = new User();
        user.setName(request.getName());
        user.setEmail(request.getEmail());
        user.setRole(UserRole.CUSTOMER.name());
        user.setPassword(passwordEncoder.encode(request.getPassword()));
        user.setCreatedAt(LocalDateTime.now());

        User savedUser = userRepository.save(user);

        Customer customer = new Customer();
        customer.setUser(savedUser);
        customer.setEmail(savedUser.getEmail());
        customer.setRole("STANDARD"); // Default customer role
        customerRepository.save(customer);
        log.debug("Created customer entry for user: {}", savedUser.getEmail());

        return UserResponseDTO.fromUser(savedUser);
    }

} 